"""HTTP API: POST /chat runs the multi-agent graph for one merchant message."""

import logging
import os
import time
import uuid
from datetime import UTC, datetime

from fastapi import FastAPI, HTTPException, Request, Security
from fastapi.responses import JSONResponse, PlainTextResponse
from pydantic import BaseModel, Field

from app.agents.common import TEMPLATES, Deps
from app.auth import api_key_header, authenticate, check_identity
from app.config import Settings, load_settings
from app.data import repository
from app.data.seed import seed
from app.graph import build_graph
from app.metrics import Metrics
from app.observability import estimated_cost_usd, merchant_ref, setup_logging
from app.prompts import load_prompt
from app.ratelimit import RateLimiter
from app.state import Handoff, Source, Usage

log = logging.getLogger("app.api")
MEMORY_TURNS = 3  # previous exchanges given to the agents as context
PROMPT_VERSIONS = {
    name: load_prompt(name)[0]
    for name in ("router", "knowledge", "support", "verifier", "synthesizer")
}


class ChatRequest(BaseModel):
    message: str = Field(min_length=1, max_length=2000)
    user_id: str = Field(min_length=1, max_length=64)
    conversation_id: str | None = Field(default=None, max_length=64)


OPERATOR_ID = r"^[A-Za-z0-9._-]{1,40}$"
SHARED_OPERATOR = "shared-operator-key"  # who acts when the shared demo key is used


class OperatorReply(BaseModel):
    message: str = Field(min_length=1, max_length=4000)
    operator: str = Field(pattern=OPERATOR_ID)  # who answered, recorded on the ticket


class OperatorClaim(BaseModel):
    operator: str = Field(pattern=OPERATOR_ID)


class ChatResponse(BaseModel):
    answer: str
    conversation_id: str
    mode: str
    route: list[str]
    tools_used: list[str]
    sources: list[Source]
    handoff: Handoff | None
    pending_action: dict | None = None
    operator_reply: dict | None = None  # shown once, on the first turn after a human reply
    trace_id: str
    latency_ms: int


def _pending_view(action: dict | None) -> dict | None:
    return {"action": action["action"], "summary": action["summary"]} if action else None


def _older_than(created_at: str, hours: float, now: str) -> bool:
    age = datetime.fromisoformat(now) - datetime.fromisoformat(created_at)
    return age.total_seconds() > hours * 3600


def create_app(
    llm=None, db_path: str | None = None, settings: Settings | None = None, retriever=None
) -> FastAPI:
    setup_logging()
    settings = settings or load_settings()
    db_path = db_path or settings.db_path
    seed(db_path)
    if llm is None and settings.providers:
        from app.llm.openai_compat import OpenAICompatClient

        llm = OpenAICompatClient(settings.providers)
    if retriever is None:
        from app.rag.retrieve import Retriever

        retriever = Retriever(settings.index_dir)

    if hasattr(retriever, "warm_up"):  # load the embedder now, not on the first request
        import threading

        def warm_up() -> None:
            seconds = retriever.warm_up()
            log.info("warm_up_done", extra={"event": "warm_up_done", "ms": int(seconds * 1000)})

        threading.Thread(target=warm_up, name="retriever-warm-up", daemon=True).start()

    deps = Deps(llm=llm, retriever=retriever, db_path=db_path, settings=settings)
    metrics = Metrics()
    graph = build_graph(deps, on_node=metrics.add_node_seconds)
    warnings: list[str] = []
    if llm and settings.log_hmac_secret == "change-me":
        # merchant_ref is reversible by enumeration with the public default secret.
        warnings.append("default_hmac_secret")
        log.warning("security_event", extra={"event": "default_hmac_secret"})
    limiter = RateLimiter(int(os.getenv("RATE_LIMIT_PER_MIN", "120")))
    ticket_ttl_hours = float(os.getenv("HANDOFF_TTL_HOURS", "24"))  # unanswered ticket expires

    def count_request(mode: str, started: float) -> None:
        """Every answered /chat turn counts, including the ones that return before the graph."""
        metrics.inc("getnet_requests_total", mode, key="mode")
        metrics.observe_request(time.perf_counter() - started)

    def count_quality(result: dict) -> None:
        """Quality counters read from the finished turn; they never change the answer."""
        from app.agents.common import TEMPLATES_PT
        from app.agents.synthesizer import NO_PAGE
        from app.llm.degraded import TEXT

        rejections = result.get("retries", 0) + (
            1 if result.get("escalate_reason") == "unverified_answer" else 0
        )
        for _ in range(rejections):
            metrics.inc("getnet_verifier_rejections_total")
        answer = result.get("answer", "")
        for reason in ("blocked", "out_of_scope", "not_found"):
            fixed = {TEMPLATES[reason], TEMPLATES_PT.get(reason, TEMPLATES[reason])}
            if answer in fixed or (reason == "not_found" and TEMPLATES[reason] in answer):
                metrics.inc("getnet_refusals_total", reason, key="reason")
        if any(t["no_account_data"] in answer for t in TEXT.values()):
            metrics.inc("getnet_account_answers_without_data_total")
        if any(n.split("{code}")[0] in answer for n in NO_PAGE.values()):
            metrics.inc("getnet_error_code_page_missing_total")

    def auth(api_key: str | None, role: str = "merchant"):
        """Authenticates the key, then applies its rate limit (429 with Retry-After)."""
        principal = authenticate(db_path, api_key, role=role)
        allowed, retry_after = limiter.check(principal.id)
        if not allowed:
            raise HTTPException(
                status_code=429, detail="rate_limited", headers={"Retry-After": str(retry_after)}
            )
        return principal

    # Same graph without an LLM: used when no key is set or every provider failed (AC-O5).
    degraded_graph = build_graph(
        Deps(llm=None, retriever=retriever, db_path=db_path, settings=settings),
        on_node=metrics.add_node_seconds,
    )
    app = FastAPI(
        title="Getnet multi-agent support",
        description="Router, Knowledge (RAG + web) and Customer Support agents.",
        version="0.1.0",
    )

    auth_failures = RateLimiter(int(os.getenv("AUTH_FAIL_PER_MIN", "20")))

    @app.middleware("http")
    async def limit_failed_auth(request: Request, call_next):
        """Invalid-key attempts are limited per client IP (the per-key limit needs a key)."""
        ip = request.client.host if request.client else "unknown"
        blocked, retry_after = auth_failures.blocked(ip)
        if blocked:
            return JSONResponse(
                {"detail": "too_many_failed_auth"},
                status_code=429,
                headers={"Retry-After": str(retry_after)},
            )
        response = await call_next(request)
        if response.status_code == 401:
            auth_failures.check(ip)
        return response

    @app.get("/health")
    def health():
        return {"status": "ok"}

    @app.get("/ready")
    def ready():
        warming = getattr(retriever, "ready", None)
        if warming is not None and not warming.is_set():
            return JSONResponse({"status": "warming_up"}, status_code=503)
        return {
            "status": "ready",
            "mode": "full" if llm else "degraded",
            "knowledge_chunks": len(getattr(retriever, "chunks", [])),
            "warnings": warnings,
        }

    @app.post("/chat", response_model=ChatResponse)
    def chat(req: ChatRequest, x_api_key: str | None = Security(api_key_header)) -> ChatResponse:
        principal = auth(x_api_key)
        check_identity(principal, req.user_id)
        started = time.perf_counter()
        trace_id = uuid.uuid4().hex[:16]
        now = datetime.now(UTC).isoformat(timespec="seconds")
        conversation_id = req.conversation_id or uuid.uuid4().hex
        owner = repository.conversation_owner(db_path, conversation_id)
        if owner is None:
            repository.create_conversation(db_path, conversation_id, principal.id, now)
        elif owner != principal.id:
            raise HTTPException(status_code=404, detail="conversation_not_found")
        stored_messages = repository.messages(db_path, conversation_id, limit=200)
        history = stored_messages[-MEMORY_TURNS * 2 :]
        summary = ""
        if len(stored_messages) > MEMORY_TURNS * 2:  # older exchanges become a short summary
            from app.agents.memory import summarize

            summary = summarize(stored_messages[: -MEMORY_TURNS * 2])
            repository.set_summary(db_path, conversation_id, summary)
        proposal = repository.pending_action(db_path, conversation_id, principal.id)
        if proposal:
            # A write action proposed in the previous turn: only an explicit yes executes it;
            # no cancels it; anything else lets it expire and the message is handled normally.
            from app.tools.support_tools import confirmation_of, execute_pending

            verdict = confirmation_of(req.message)
            if verdict == "confirm":
                answer, route = execute_pending(db_path, proposal, principal.id), "confirmed_action"
            else:
                repository.close_action(db_path, proposal["id"], "cancelled")
                answer, route = "Ok, I cancelled that request.", "cancelled_action"
            if verdict:
                from app.agents.guard import mask_pii

                # Same rule as every other turn: memory never keeps raw PII.
                repository.add_message(db_path, conversation_id, "user", mask_pii(req.message), now)
                repository.add_message(db_path, conversation_id, "assistant", answer, now)
                count_request("full" if llm else "degraded", started)
                return ChatResponse(
                    answer=answer,
                    conversation_id=conversation_id,
                    mode="full" if llm else "degraded",
                    route=[route],
                    tools_used=[],
                    sources=[],
                    handoff=None,
                    trace_id=trace_id,
                    latency_ms=int((time.perf_counter() - started) * 1000),
                )
        pending = repository.open_ticket_for(db_path, conversation_id)
        if pending and _older_than(pending["created_at"], ticket_ttl_hours, now):
            # Nobody answered in time: the ticket expires and the assistant answers again.
            if repository.expire_ticket(db_path, pending["ticket_id"], conversation_id):
                repository.audit(
                    db_path,
                    "system",
                    "ticket_expired",
                    now,
                    pending["ticket_id"],
                    conversation_id,
                    f"ttl_hours={ticket_ttl_hours:g}",
                )
            pending = None
        if pending:  # paused for a human: no agent runs, the message joins the ticket
            from app.agents.guard import mask_pii

            repository.add_message(db_path, conversation_id, "user", mask_pii(req.message), now)
            count_request("full" if llm else "degraded", started)
            return ChatResponse(
                answer="An operator is handling this conversation and will reply here.",
                conversation_id=conversation_id,
                mode="full" if llm else "degraded",
                route=["handoff_pending"],
                tools_used=[],
                sources=[],
                handoff=Handoff(ticket_id=pending["ticket_id"], reason=pending["reason"]),
                trace_id=trace_id,
                latency_ms=int((time.perf_counter() - started) * 1000),
            )
        operator_reply = repository.take_undelivered_reply(db_path, conversation_id, now)
        state = {
            "merchant_id": principal.id,  # from the API key, never from the body or the LLM
            "conversation_id": conversation_id,
            "trace_id": trace_id,
            "mode": "full" if llm else "degraded",
            "message_raw": req.message,
            "history": history,
            "summary": summary,
            "handoff_answered": operator_reply is not None
            or repository.has_answered_ticket(db_path, conversation_id),
            "route": [],
            "usage": Usage(),
        }
        try:
            result = (graph if llm else degraded_graph).invoke(state)
        except Exception:
            log.exception("graph_failed", extra={"trace_id": trace_id})  # no ids, no message
            try:
                result = degraded_graph.invoke({**state, "mode": "degraded"})
                metrics.inc("getnet_llm_fallbacks_total")
            except Exception:
                log.exception("degraded_failed", extra={"trace_id": trace_id})
                result = {**state, "answer": TEMPLATES["unavailable"], "mode": "degraded"}
        answer, mode = result["answer"], result.get("mode", "full")
        count_request(mode, started)
        if result.get("block_reason"):
            metrics.inc("getnet_blocked_total", result["block_reason"], key="reason")
        if result.get("handoff"):
            metrics.inc("getnet_handoffs_total", result["handoff"].reason, key="reason")
        for tool in result.get("tools_used", []):
            metrics.inc("getnet_tool_calls_total", tool, key="tool")
        count_quality(result)
        usage = result.get("usage") or Usage()
        log.info(
            "request_done",
            extra={
                "trace_id": trace_id,
                "merchant_ref": merchant_ref(principal.id, settings.log_hmac_secret),
                "mode": mode,
                "route": result.get("route", []),
                "tools": result.get("tools_used", []),
                "blocked": result.get("block_reason"),
                "llm_calls": usage.llm_calls,
                "input_tokens": usage.input_tokens,
                "output_tokens": usage.output_tokens,
                "cost_usd": estimated_cost_usd(usage.input_tokens, usage.output_tokens),
                "prompts": PROMPT_VERSIONS,
                "latency_ms": int((time.perf_counter() - started) * 1000),
            },
        )
        # Only the masked message is stored: memory never keeps raw PII.
        if result.get("block_reason"):
            stored = "[message blocked by the guard]"
        else:  # also when both graphs failed: keep the masked text, never a false label
            from app.agents.guard import mask_pii

            stored = (
                result.get("message_user") or result.get("message_masked") or mask_pii(req.message)
            )
        repository.add_message(db_path, conversation_id, "user", stored, now)
        repository.add_message(db_path, conversation_id, "assistant", answer, now)
        return ChatResponse(
            answer=answer,
            conversation_id=conversation_id,
            mode=mode,
            operator_reply=operator_reply,
            pending_action=_pending_view(
                repository.pending_action(db_path, conversation_id, principal.id)
            ),
            route=result.get("route", []),
            tools_used=result.get("tools_used", []),
            sources=result.get("sources", []),
            handoff=result.get("handoff"),
            trace_id=trace_id,
            latency_ms=int((time.perf_counter() - started) * 1000),
        )

    @app.get("/conversations/{conversation_id}")
    def conversation(conversation_id: str, x_api_key: str | None = Security(api_key_header)):
        principal = auth(x_api_key)
        if repository.conversation_owner(db_path, conversation_id) != principal.id:
            raise HTTPException(status_code=404, detail="conversation_not_found")
        return {
            "conversation_id": conversation_id,
            "status": repository.conversation_status(db_path, conversation_id),
            "messages": repository.messages(db_path, conversation_id),
        }

    @app.get("/metrics", response_class=PlainTextResponse)
    def prometheus(x_api_key: str | None = Security(api_key_header)):
        """Prometheus text format; operator key required (scrape with the X-API-Key header)."""
        auth(x_api_key, role="operator")
        return metrics.render()

    @app.get("/operator/tickets")
    def list_tickets(x_api_key: str | None = Security(api_key_header)):
        auth(x_api_key, role="operator")
        return {"tickets": repository.tickets(db_path)}

    @app.get("/operator/tickets/{ticket_id}")
    def ticket_detail(ticket_id: str, x_api_key: str | None = Security(api_key_header)):
        """Everything an operator needs to answer: reason, status and the conversation
        so far (messages are stored masked)."""
        auth(x_api_key, role="operator")
        found = repository.ticket_detail(db_path, ticket_id)
        if not found:
            raise HTTPException(status_code=404, detail="ticket_not_found")
        return {**found, "messages": repository.messages(db_path, found["conversation_id"])}

    def operator_name(principal, claimed: str) -> str:
        """A personal operator key fixes who acts (another name is 403). The shared demo key
        cannot act in a named operator's name: it is recorded as "shared-operator-key"."""
        if principal.id == "operator":
            return SHARED_OPERATOR
        if claimed != principal.id.removeprefix("operator-"):
            raise HTTPException(status_code=403, detail="operator_mismatch")
        return claimed

    @app.post("/operator/tickets/{ticket_id}/reply")
    def reply(
        ticket_id: str, body: OperatorReply, x_api_key: str | None = Security(api_key_header)
    ):
        principal = auth(x_api_key, role="operator")
        name = operator_name(principal, body.operator)
        found = repository.ticket(db_path, ticket_id)
        if not found:
            raise HTTPException(status_code=404, detail="ticket_not_found")
        # One transaction; a second reply, or one by someone other than the claimer, gets 409.
        now = datetime.now(UTC).isoformat(timespec="seconds")
        if not repository.answer_ticket(
            db_path, ticket_id, name, found["conversation_id"], body.message, now
        ):
            raise HTTPException(status_code=409, detail="ticket_not_answerable")
        repository.audit(
            db_path, principal.id, "reply", now, ticket_id, found["conversation_id"], name
        )
        step = run_pending_step(found, now)
        return {"ticket_id": ticket_id, "status": "answered", "pending_step": step}

    def run_pending_step(ticket: dict, now: str) -> dict | None:
        """After the operator's reply, runs the account step the handoff interrupted (once),
        for the ticket's merchant; its answer is delivered together with the reply."""
        import json

        from app.agents import support
        from app.state import RouterDecision

        plan = json.loads(ticket.get("pending_plan") or "null")
        if not plan or "support" not in plan["steps"]:
            return None
        state = {
            "merchant_id": ticket["merchant_id"],
            "conversation_id": ticket["conversation_id"],
            "message_masked": plan["message"],
            "decision": RouterDecision(
                intents=["account"], confidence=1.0, plan=["support"], language=plan["language"]
            ),
            "route": [],
            "usage": Usage(),
        }
        try:
            result = support.resolve(state, deps)
        except Exception:  # provider down: the rule-based Support answers instead
            result = support.resolve(state, Deps(llm=None, retriever=retriever, db_path=db_path))
        answer = result["drafts"][-1]
        repository.add_followup(
            db_path, ticket["ticket_id"], ticket["conversation_id"], answer, now
        )
        repository.audit(
            db_path,
            "system",
            "pending_step_executed",
            now,
            ticket["ticket_id"],
            ticket["conversation_id"],
            "support " + ",".join(result["tools_used"]),
        )
        return {"agent": "support", "answer": answer, "tools_used": result["tools_used"]}

    @app.post("/operator/tickets/{ticket_id}/claim")
    def claim(
        ticket_id: str, body: OperatorClaim, x_api_key: str | None = Security(api_key_header)
    ):
        principal = auth(x_api_key, role="operator")
        name = operator_name(principal, body.operator)
        found = repository.ticket(db_path, ticket_id)
        if not found:
            raise HTTPException(status_code=404, detail="ticket_not_found")
        if not repository.claim_ticket(db_path, ticket_id, name):
            raise HTTPException(status_code=409, detail="ticket_already_claimed_or_closed")
        now = datetime.now(UTC).isoformat(timespec="seconds")
        repository.audit(
            db_path, principal.id, "claim", now, ticket_id, found["conversation_id"], name
        )
        return {"ticket_id": ticket_id, "claimed_by": name}

    return app
