"""Stage 3: remote generator opt-in, budget ledger, and consent tests."""

from __future__ import annotations

import json
import tempfile
from pathlib import Path

import pytest

from groundedvn.generation.openai_compatible import (
    BudgetExceeded,
    BudgetLedger,
    ConsentError,
    OpenAICompatibleGenerator,
    RemoteGenerationDisabled,
    validate_pricing_ref,
)


def test_remote_disabled_by_default() -> None:
    gen = OpenAICompatibleGenerator(allow_remote=False)
    with pytest.raises(RemoteGenerationDisabled):
        gen.generate("query", provider_consent=True, budget_acknowledgment="local-only")


def test_no_consent_raises() -> None:
    with tempfile.TemporaryDirectory() as tmp:
        ledger = BudgetLedger(Path(tmp) / "ledger.json")
        gen = OpenAICompatibleGenerator(
            allow_remote=True,
            api_key="test-key",
            budget_ledger=ledger,
        )
        with pytest.raises(ConsentError, match="provider_consent"):
            gen.generate("query", provider_consent=False, budget_acknowledgment="local-only")


def test_unknown_pricing_ref_raises() -> None:
    with pytest.raises(ConsentError, match="Unknown pricing ref"):
        validate_pricing_ref("made-up-ref-xyz")


def test_known_pricing_ref_accepted() -> None:
    validate_pricing_ref("openai-gpt4o-mini-2025-07-snapshot")
    validate_pricing_ref("local-only")


def test_budget_ledger_daily_limit() -> None:
    with tempfile.TemporaryDirectory() as tmp:
        ledger = BudgetLedger(Path(tmp) / "ledger.json", daily_limit_tokens=100)
        ledger.reserve(90)
        with pytest.raises(BudgetExceeded, match="Daily"):
            ledger.reserve(20)


def test_budget_ledger_monthly_limit() -> None:
    with tempfile.TemporaryDirectory() as tmp:
        ledger = BudgetLedger(Path(tmp) / "ledger.json", monthly_limit_tokens=50)
        ledger.reserve(40)
        with pytest.raises(BudgetExceeded, match="Monthly"):
            ledger.reserve(20)


def test_budget_ledger_persists() -> None:
    with tempfile.TemporaryDirectory() as tmp:
        path = Path(tmp) / "ledger.json"
        ledger1 = BudgetLedger(path, daily_limit_tokens=1000)
        ledger1.reserve(300)
        # Reload from disk
        ledger2 = BudgetLedger(path, daily_limit_tokens=1000)
        assert ledger2.daily_used() == 300


def test_budget_ledger_atomic_rollback_on_partial() -> None:
    """Budget must not be partially consumed if monthly check fails."""
    with tempfile.TemporaryDirectory() as tmp:
        ledger = BudgetLedger(
            Path(tmp) / "ledger.json",
            daily_limit_tokens=10_000,
            monthly_limit_tokens=50,
        )
        ledger.reserve(40)
        daily_before = ledger.daily_used()
        monthly_before = ledger.monthly_used()
        with pytest.raises(BudgetExceeded):
            ledger.reserve(20)
        # Ledger state must not have changed
        assert ledger.daily_used() == daily_before
        assert ledger.monthly_used() == monthly_before


def test_no_api_key_with_allow_remote() -> None:
    with pytest.raises(ConsentError, match="api_key"):
        OpenAICompatibleGenerator(allow_remote=True, api_key="")
