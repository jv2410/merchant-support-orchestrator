"""Business clock: merchants are in Brazil, so 'today' and 'yesterday' follow São Paulo time
regardless of the server's timezone (containers usually run in UTC)."""

from datetime import date, datetime
from zoneinfo import ZoneInfo

BUSINESS_TZ = ZoneInfo("America/Sao_Paulo")


def today() -> date:
    return datetime.now(BUSINESS_TZ).date()
