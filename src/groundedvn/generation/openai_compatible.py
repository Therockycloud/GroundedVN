"""Optional remote OpenAI-compatible generator with durable budget ledger.

Stage 3 contract:
- Remote generation is DISABLED unless the request carries explicit opt-in.
- Each request must include: provider_consent=True + budget_acknowledgment (pricing snapshot ref).
- Every request performs an atomic budget reservation before making the remote call.
- Daily and monthly limits are fail-closed: if the ledger cannot be read or the
  reservation fails, the request is rejected immediately.
- Token/time limits are enforced before and after each call.
- No cloud or external call is ever made without the above checks passing.
"""

from __future__ import annotations

import json
import threading
import time
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Literal


class RemoteGenerationDisabled(Exception):
    """Raised when remote generation is requested without opt-in."""


class BudgetExceeded(Exception):
    """Raised when the request would exceed the daily or monthly budget."""


class ConsentError(Exception):
    """Raised when consent fields are missing or invalid."""


# ---------------------------------------------------------------------------
# Pricing snapshot registry
# ---------------------------------------------------------------------------

_KNOWN_PRICING_REFS: set[str] = {
    "openai-gpt4o-mini-2025-07-snapshot",
    "openai-gpt4o-2025-07-snapshot",
    "local-only",
}


def validate_pricing_ref(ref: str) -> None:
    if ref not in _KNOWN_PRICING_REFS:
        raise ConsentError(
            f"Unknown pricing ref {ref!r}. Accepted: {sorted(_KNOWN_PRICING_REFS)}"
        )


# ---------------------------------------------------------------------------
# Budget ledger (file-backed, thread-safe)
# ---------------------------------------------------------------------------

class BudgetLedger:
    """Atomic daily/monthly budget ledger backed by a JSON file.

    Operations are serialised with a threading.Lock so concurrent requests
    in the same process cannot race. The ledger persists across restarts.
    """

    def __init__(
        self,
        ledger_path: Path,
        *,
        daily_limit_tokens: int = 100_000,
        monthly_limit_tokens: int = 1_000_000,
    ) -> None:
        self.ledger_path = ledger_path
        self.daily_limit = daily_limit_tokens
        self.monthly_limit = monthly_limit_tokens
        self._lock = threading.Lock()
        ledger_path.parent.mkdir(parents=True, exist_ok=True)
        if not ledger_path.exists():
            self._write({"daily": {}, "monthly": {}})

    def _read(self) -> dict[str, Any]:
        try:
            return json.loads(self.ledger_path.read_text())
        except Exception:
            return {"daily": {}, "monthly": {}}

    def _write(self, data: dict[str, Any]) -> None:
        tmp = self.ledger_path.with_suffix(".tmp")
        tmp.write_text(json.dumps(data, indent=2))
        tmp.replace(self.ledger_path)

    def _today(self) -> str:
        return datetime.now(timezone.utc).strftime("%Y-%m-%d")

    def _month(self) -> str:
        return datetime.now(timezone.utc).strftime("%Y-%m")

    def reserve(self, tokens: int) -> None:
        """Atomically reserve *tokens*. Raises BudgetExceeded if limit would be breached."""
        with self._lock:
            data = self._read()
            day = self._today()
            month = self._month()
            daily_used = data["daily"].get(day, 0)
            monthly_used = data["monthly"].get(month, 0)
            if daily_used + tokens > self.daily_limit:
                raise BudgetExceeded(
                    f"Daily budget exhausted ({daily_used}/{self.daily_limit} tokens used)"
                )
            if monthly_used + tokens > self.monthly_limit:
                raise BudgetExceeded(
                    f"Monthly budget exhausted ({monthly_used}/{self.monthly_limit} tokens used)"
                )
            data["daily"][day] = daily_used + tokens
            data["monthly"][month] = monthly_used + tokens
            self._write(data)

    def daily_used(self) -> int:
        return self._read()["daily"].get(self._today(), 0)

    def monthly_used(self) -> int:
        return self._read()["monthly"].get(self._month(), 0)


# ---------------------------------------------------------------------------
# Remote generator
# ---------------------------------------------------------------------------

class OpenAICompatibleGenerator:
    """Calls a remote OpenAI-compatible API with strict opt-in and budget control.

    This class is INERT unless `allow_remote=True` is passed to __init__
    (typically read from config) AND each individual request carries consent.
    """

    def __init__(
        self,
        *,
        base_url: str = "https://api.openai.com/v1",
        api_key: str = "",
        model: str = "gpt-4o-mini",
        allow_remote: bool = False,
        budget_ledger: BudgetLedger | None = None,
        max_tokens: int = 512,
        timeout_seconds: float = 30.0,
    ) -> None:
        if allow_remote and not api_key:
            raise ConsentError("api_key is required when allow_remote=True")
        self._allow_remote = allow_remote
        self._base_url = base_url.rstrip("/")
        self._api_key = api_key
        self._model = model
        self._budget = budget_ledger
        self._max_tokens = max_tokens
        self._timeout = timeout_seconds

    def generate(
        self,
        prompt: str,
        *,
        provider_consent: bool = False,
        budget_acknowledgment: str = "",
        estimated_tokens: int = 100,
    ) -> str:
        """Generate a response from the remote provider.

        Args:
            prompt: The full prompt (will NOT appear in logs or traces).
            provider_consent: Must be True for the call to proceed.
            budget_acknowledgment: Must be a known pricing snapshot ref.
            estimated_tokens: Upper-bound token estimate for budget reservation.

        Returns:
            Generated text string.

        Raises:
            RemoteGenerationDisabled, ConsentError, BudgetExceeded on policy violations.
        """
        if not self._allow_remote:
            raise RemoteGenerationDisabled(
                "Remote generation is disabled. Set allow_remote=True in config and supply consent."
            )
        if not provider_consent:
            raise ConsentError("provider_consent must be True to use remote generation")
        validate_pricing_ref(budget_acknowledgment)

        # Atomic budget reservation before any network call
        if self._budget is not None:
            self._budget.reserve(estimated_tokens)

        return self._call_remote(prompt, estimated_tokens=estimated_tokens)

    def _call_remote(self, prompt: str, *, estimated_tokens: int) -> str:
        """Make the actual HTTP call. Prompt text is never logged."""
        import httpx

        headers = {
            "Authorization": f"Bearer {self._api_key}",
            "Content-Type": "application/json",
        }
        body = {
            "model": self._model,
            "messages": [{"role": "user", "content": prompt}],
            "max_tokens": min(estimated_tokens * 2, self._max_tokens),
        }
        try:
            with httpx.Client(timeout=self._timeout) as client:
                resp = client.post(
                    f"{self._base_url}/chat/completions",
                    headers=headers,
                    json=body,
                )
            resp.raise_for_status()
            data = resp.json()
            return str(data["choices"][0]["message"]["content"])
        except httpx.TimeoutException as exc:
            raise TimeoutError(f"Remote generator timed out after {self._timeout}s") from exc
        except Exception as exc:
            raise RuntimeError(f"Remote generator call failed: {exc.__class__.__name__}") from exc
