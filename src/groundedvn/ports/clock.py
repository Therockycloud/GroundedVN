"""Deterministic clock boundary."""

from __future__ import annotations

from datetime import datetime
from typing import Protocol

from groundedvn.domain.models import utcnow


class Clock(Protocol):
    def now(self) -> datetime: ...


class SystemClock:
    def now(self) -> datetime:
        return utcnow()
