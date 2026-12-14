"""LLM client for OpenAI-compatible endpoints (tested with Gemini; current Claude models reject
its temperature and json_object, so Anthropic needs an adapter)."""

import json
import time

from openai import APIStatusError, OpenAI
from pydantic import BaseModel, ValidationError

from app.config import ProviderConfig
from app.llm.base import LLMError, LLMResponse, ToolCall


class OpenAICompatClient:
    """Tries each configured provider in order; retries transient errors with backoff."""

    def __init__(self, providers: list[ProviderConfig], retries: int = 2, timeout: float = 30.0):
        if not providers:
            raise LLMError("No LLM provider configured")
        self._providers = providers
        self._retries = retries
        self._clients = {
            p.name: OpenAI(api_key=p.api_key, base_url=p.base_url, timeout=timeout)
            for p in providers
        }

    def complete(self, messages, *, agent, schema=None, tools=None) -> LLMResponse:
        errors = []
        for provider in self._providers:
            for attempt in range(self._retries + 1):
                try:
                    return self._call(provider, messages, schema, tools)
                except (ValidationError, json.JSONDecodeError) as exc:
                    errors.append(f"{provider.name}: invalid output ({exc.__class__.__name__})")
                    break  # a repair was already attempted inside _call
                except APIStatusError as exc:
                    errors.append(f"{provider.name}: HTTP {exc.status_code}")
                    if exc.status_code < 500 and exc.status_code != 429:
                        break  # a client error will not succeed on retry
                    time.sleep(min(2**attempt, 8))
                except Exception as exc:  # network, rate limit, 5xx
                    errors.append(f"{provider.name}: {exc.__class__.__name__}")
                    time.sleep(min(2**attempt, 8))
        raise LLMError(f"All providers failed for agent '{agent}': {errors}")

    def _call(self, provider, messages, schema, tools) -> LLMResponse:
        client = self._clients[provider.name]
        kwargs = {"model": provider.model, "messages": messages, "temperature": 0}
        if tools:
            kwargs["tools"] = tools
        if schema:
            kwargs["response_format"] = {"type": "json_object"}
        resp = client.chat.completions.create(**kwargs)
        msg = resp.choices[0].message
        out = LLMResponse(
            text=msg.content or "",
            model=provider.model,
            input_tokens=getattr(resp.usage, "prompt_tokens", 0) or 0,
            output_tokens=getattr(resp.usage, "completion_tokens", 0) or 0,
        )
        if msg.tool_calls:
            out.assistant_message = msg.model_dump(exclude_none=True)
        for tc in msg.tool_calls or []:
            out.tool_calls.append(
                ToolCall(tc.id, tc.function.name, json.loads(tc.function.arguments or "{}"))
            )
        if schema and not out.tool_calls:
            out.parsed = self._parse_or_repair(client, provider, messages, out.text, schema)
        return out

    def _parse_or_repair(self, client, provider, messages, text, schema: type[BaseModel]):
        try:
            return schema.model_validate_json(text)
        except ValidationError as exc:
            repair = messages + [
                {"role": "assistant", "content": text},
                {
                    "role": "user",
                    "content": f"Your JSON did not match the schema: {exc.errors()[:3]}. "
                    "Reply with corrected JSON only.",
                },
            ]
            resp = client.chat.completions.create(
                model=provider.model,
                messages=repair,
                temperature=0,
                response_format={"type": "json_object"},
            )
            return schema.model_validate_json(resp.choices[0].message.content or "")
