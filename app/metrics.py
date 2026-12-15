"""Prometheus counters in the text exposition format (no extra dependency)."""

from collections import Counter
from threading import Lock

HELP = {
    "getnet_requests_total": "Chat requests answered, by mode (full or degraded).",
    "getnet_blocked_total": "Messages blocked by the guard, by reason.",
    "getnet_handoffs_total": "Conversations handed to a human operator, by reason.",
    "getnet_llm_fallbacks_total": "Requests rerun on the degraded graph after an LLM failure.",
    "getnet_tool_calls_total": "Tool calls made by the agents, by tool.",
    "getnet_verifier_rejections_total": "Knowledge drafts rejected by the verifier.",
    "getnet_refusals_total": "Answers that were a fixed refusal, by reason.",
    "getnet_account_answers_without_data_total": "Account questions answered without data.",
    "getnet_error_code_page_missing_total": "Error-code explanations replaced (no page).",
}


BUCKETS = (0.5, 1, 2, 5, 10, 20, 40)


class Metrics:
    def __init__(self):
        self._lock = Lock()
        self._counters: dict[str, Counter] = {name: Counter() for name in HELP}
        self._bucket_counts = [0] * len(BUCKETS)
        self._requests, self._request_sum = 0, 0.0
        self._node_seconds: Counter = Counter()

    def observe_request(self, seconds: float) -> None:
        with self._lock:
            self._requests += 1
            self._request_sum += seconds
            for i, upper in enumerate(BUCKETS):
                if seconds <= upper:
                    self._bucket_counts[i] += 1

    def add_node_seconds(self, node: str, seconds: float) -> None:
        with self._lock:
            self._node_seconds[node] += seconds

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
            lines += [
                "# HELP getnet_request_seconds Chat request latency in seconds.",
                "# TYPE getnet_request_seconds histogram",
            ]
            for upper, count in zip(BUCKETS, self._bucket_counts, strict=True):
                lines.append(f'getnet_request_seconds_bucket{{le="{upper}"}} {count}')
            lines += [
                f'getnet_request_seconds_bucket{{le="+Inf"}} {self._requests}',
                f"getnet_request_seconds_sum {self._request_sum:.3f}",
                f"getnet_request_seconds_count {self._requests}",
                "# HELP getnet_node_seconds_total Time spent in each graph node.",
                "# TYPE getnet_node_seconds_total counter",
            ]
            for node, seconds in sorted(self._node_seconds.items()):
                lines.append(f'getnet_node_seconds_total{{node="{node}"}} {seconds:.3f}')
        return "\n".join(lines) + "\n"
