"""HTTP API: POST /chat runs the multi-agent graph for one merchant message."""

import logging
import time
import uuid

from fastapi import FastAPI, Header
from pydantic import BaseModel, Field

from app.agents.common import TEMPLATES, Deps
from app.auth import authenticate, check_identity
from app.config import Settings, load_settings
from app.data.seed import seed
from app.graph import build_graph
from app.state import Handoff, Source, Usage

log = logging.getLogger("app.api")


class ChatRequest(BaseModel):
    message: str = Field(min_length=1, max_length=2000)
    user_id: str = Field(min_length=1, max_length=64)
    conversation_id: str | None = Field(default=None, max_length=64)


class ChatResponse(BaseModel):
    answer: str
    conversation_id: str
    mode: str
    route: list[str]
    tools_used: list[str]
    sources: list[Source]
    handoff: Handoff | None
    trace_id: str
    latency_ms: int


def create_app(
    llm=None, db_path: str | None = None, settings: Settings | None = None, retriever=None
) -> FastAPI:
    settings = settings or load_settings()
    db_path = db_path or settings.db_path
    seed(db_path)
    if llm is None and settings.providers:
        from app.llm.openai_compat import OpenAICompatClient

        llm = OpenAICompatClient(settings.providers)
    if retriever is None:
        from app.rag.retrieve import Retriever

        retriever = Retriever(settings.index_dir)

    deps = Deps(llm=llm, retriever=retriever, db_path=db_path, settings=settings)
    graph = build_graph(deps)
    app = FastAPI(
        title="Getnet multi-agent support",
        description="Router, Knowledge (RAG + web) and Customer Support agents.",
        version="0.1.0",
    )

    @app.get("/health")
    def health():
        return {"status": "ok"}

    @app.get("/ready")
    def ready():
        return {
            "status": "ready",
            "mode": "full" if llm else "degraded",
            "knowledge_chunks": len(getattr(retriever, "chunks", [])),
        }

    @app.post("/chat", response_model=ChatResponse)
    def chat(req: ChatRequest, x_api_key: str | None = Header(default=None)) -> ChatResponse:
        principal = authenticate(db_path, x_api_key)
        check_identity(principal, req.user_id)
        started = time.perf_counter()
        trace_id = uuid.uuid4().hex[:16]
        conversation_id = req.conversation_id or uuid.uuid4().hex
        state = {
            "merchant_id": principal.id,  # from the API key, never from the body or the LLM
            "conversation_id": conversation_id,
            "trace_id": trace_id,
            "mode": "full",
            "message_masked": req.message,
            "history": [],
            "route": [],
            "usage": Usage(),
        }
        try:
            result = graph.invoke(state)
            answer, mode = result["answer"], "full"
        except Exception:
            log.exception("graph_failed", extra={"trace_id": trace_id})
            result, answer, mode = state, TEMPLATES["unavailable"], "degraded"
        return ChatResponse(
            answer=answer,
            conversation_id=conversation_id,
            mode=mode,
            route=result.get("route", []),
            tools_used=result.get("tools_used", []),
            sources=result.get("sources", []),
            handoff=result.get("handoff"),
            trace_id=trace_id,
            latency_ms=int((time.perf_counter() - started) * 1000),
        )

    return app
