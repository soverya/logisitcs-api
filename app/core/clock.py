from datetime import UTC, date, datetime
from typing import Annotated

from fastapi import Depends


def utc_today() -> date:
    """Today's date in UTC. Override this dependency in tests to control time."""
    return datetime.now(UTC).date()


TodayDep = Annotated[date, Depends(utc_today)]
