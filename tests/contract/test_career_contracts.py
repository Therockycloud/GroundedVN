"""Contract tests for career-system vendoring and blueprint integrity."""

from __future__ import annotations

import hashlib
import json
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
CONTRACTS = ROOT / "docs" / "contracts" / "career-system"
BLUEPRINT = ROOT / "docs" / "blueprints" / "groundedvn-blueprint.md"
EXPECTED_BLUEPRINT_SHA = "8d429e1339187d1ca64fdb39c04881f344e72289d7f531d4d13ed1a12c7fcc54"


def sha256(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def test_blueprint_snapshot_matches_approved_hash() -> None:
    assert BLUEPRINT.exists()
    assert sha256(BLUEPRINT) == EXPECTED_BLUEPRINT_SHA


def test_career_system_manifest_hashes() -> None:
    manifest = json.loads((CONTRACTS / "manifest.json").read_text(encoding="utf-8"))
    assert manifest["blueprint"]["sha256"] == EXPECTED_BLUEPRINT_SHA
    for entry in manifest["files"]:
        path = CONTRACTS / entry["path"]
        assert path.exists(), entry["path"]
        assert sha256(path) == entry["sha256"], entry["path"]


def test_gate_receipt_schema_is_valid_json_schema() -> None:
    schema = json.loads((CONTRACTS / "GATE_RECEIPT_SCHEMA.json").read_text(encoding="utf-8"))
    assert schema.get("$schema") or schema.get("type") or "properties" in schema
    assert "properties" in schema or "$defs" in schema or "definitions" in schema
