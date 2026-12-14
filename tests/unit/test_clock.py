from datetime import UTC, datetime

from app import clock


def test_business_day_follows_sao_paulo_not_utc(monkeypatch):
    # 01:30 UTC on Dec 14 is still Dec 13 in São Paulo (UTC-3).
    class FakeDatetime(datetime):
        @classmethod
        def now(cls, tz=None):
            return datetime(2026, 12, 14, 1, 30, tzinfo=UTC).astimezone(tz)

    monkeypatch.setattr(clock, "datetime", FakeDatetime)
    assert clock.today().isoformat() == "2026-12-13"
