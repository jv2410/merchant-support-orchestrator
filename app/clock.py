"""Business clock: merchants are in Brazil, so 'today' and 'yesterday' follow São Paulo time
regardless of the server's timezone (containers usually run in UTC)."""

import os
from datetime import date, datetime
from zoneinfo import ZoneInfo

BUSINESS_TZ = ZoneInfo("America/Sao_Paulo")


def today() -> date:
    """São Paulo date; FREEZE_DATE=YYYY-MM-DD pins it (used to replay a recorded run)."""
    frozen = os.getenv("FREEZE_DATE")
    return date.fromisoformat(frozen) if frozen else datetime.now(BUSINESS_TZ).date()
