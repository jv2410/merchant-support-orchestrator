"""deploy/alerts.yml may only reference metrics that /metrics actually exposes."""

import re
from pathlib import Path

from app.metrics import Metrics

ROOT = Path(__file__).resolve().parents[2]


def test_alert_rules_use_only_exposed_metrics_and_labels():
    rules = (ROOT / "deploy/alerts.yml").read_text(encoding="utf-8")
    metrics = Metrics()
    metrics.inc("getnet_requests_total", "full", key="mode")
    metrics.inc("getnet_requests_total", "degraded", key="mode")
    metrics.observe_request(1.0)
    exposed = set(re.findall(r"^(getnet_\w+)", metrics.render(), re.M))
    used = set(re.findall(r"\bgetnet_\w+", rules))
    assert used and used <= exposed, used - exposed
    assert set(re.findall(r'mode="(\w+)"', rules)) <= {"full", "degraded"}
    assert rules.count("- alert:") >= 5
