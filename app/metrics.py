"""Prometheus counters in the text exposition format (no extra dependency)."""

from collections import Counter
from threading import Lock

HELP = {
    "getnet_requests_total": "Chat requests answered, by mode (full or degraded).",
    "getnet_blocked_total": "Messages blocked by the guard, by reason.",
    "getnet_handoffs_total": "Conversations handed to a human operator, by reason.",
    "getnet_llm_fallbacks_total": "Requests rerun on the degraded graph after an LLM failure.",
    "getnet_tool_calls_total": "Tool calls made by the agents, by tool.",
}


class Metrics:
    def __init__(self):
        self._lock = Lock()
        self._counters: dict[str, Counter] = {name: Counter() for name in HELP}

    def inc(self, name: str, label: str | None = None, key: str = "") -> None:
        with self._lock:
            self._counters[name][(key, label) if label is not None else ("", "")] += 1

    def render(self) -> str:
        lines = []
        with self._lock:
            for name, help_text in HELP.items():
                lines += [f"# HELP {name} {help_text}", f"# TYPE {name} counter"]
                if not self._counters[name]:
                    lines.append(f"{name} 0")
                for (key, label), value in sorted(self._counters[name].items()):
                    labels = f'{{{key}="{label}"}}' if key else ""
                    lines.append(f"{name}{labels} {value}")
        return "\n".join(lines) + "\n"
