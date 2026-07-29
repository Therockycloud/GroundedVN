"""Stage 3 auth: token hash/expiry/revocation/workspace/scope and CORS tests."""

from __future__ import annotations

import time
from datetime import datetime, timezone

import pytest

from groundedvn.adapters.auth import (
    LocalTokenStore,
    build_cors_allow_list,
    generate_token,
    hash_token,
    verify_token,
)


def test_token_is_64_hex_chars() -> None:
    token = generate_token()
    assert len(token) == 64
    assert all(c in "0123456789abcdef" for c in token)


def test_hash_is_sha256_hex() -> None:
    token = generate_token()
    h = hash_token(token)
    assert len(h) == 64
    assert h != token


def test_verify_correct_token() -> None:
    token = generate_token()
    h = hash_token(token)
    assert verify_token(token, h) is True


def test_verify_wrong_token() -> None:
    token = generate_token()
    h = hash_token(token)
    wrong = generate_token()
    assert verify_token(wrong, h) is False


def test_token_store_issue_and_verify() -> None:
    store = LocalTokenStore()
    token = store.issue(workspace_id="wsp_TEST", scopes=["query"])
    record = store.verify(token, required_workspace_id="wsp_TEST", required_scope="query")
    assert record is not None
    assert record.workspace_id == "wsp_TEST"


def test_token_store_wrong_workspace() -> None:
    store = LocalTokenStore()
    token = store.issue(workspace_id="wsp_A", scopes=["query"])
    record = store.verify(token, required_workspace_id="wsp_B", required_scope="query")
    assert record is None


def test_token_store_wrong_scope() -> None:
    store = LocalTokenStore()
    token = store.issue(workspace_id="wsp_A", scopes=["query"])
    record = store.verify(token, required_workspace_id="wsp_A", required_scope="admin")
    assert record is None


def test_token_store_expiry() -> None:
    store = LocalTokenStore()
    token = store.issue(workspace_id="wsp_A", scopes=["query"], ttl_seconds=0)
    # ttl=0 means already expired at issuance
    time.sleep(0.01)
    record = store.verify(token, required_workspace_id="wsp_A", required_scope="query")
    assert record is None


def test_token_store_no_expiry() -> None:
    store = LocalTokenStore()
    token = store.issue(workspace_id="wsp_A", scopes=["ingest"], ttl_seconds=None)
    record = store.verify(token, required_workspace_id="wsp_A", required_scope="ingest")
    assert record is not None
    assert record.expires_at is None


def test_token_store_revocation() -> None:
    store = LocalTokenStore()
    token = store.issue(workspace_id="wsp_A", scopes=["query"])
    assert store.verify(token, required_workspace_id="wsp_A", required_scope="query") is not None
    revoked = store.revoke(token)
    assert revoked is True
    assert store.verify(token, required_workspace_id="wsp_A", required_scope="query") is None


def test_revoke_nonexistent_returns_false() -> None:
    store = LocalTokenStore()
    token = generate_token()
    assert store.revoke(token) is False


def test_revoke_all_for_workspace() -> None:
    store = LocalTokenStore()
    t1 = store.issue(workspace_id="wsp_A", scopes=["query"])
    t2 = store.issue(workspace_id="wsp_A", scopes=["ingest"])
    t3 = store.issue(workspace_id="wsp_B", scopes=["query"])
    count = store.revoke_all_for_workspace("wsp_A")
    assert count == 2
    assert store.verify(t1, required_workspace_id="wsp_A", required_scope="query") is None
    assert store.verify(t2, required_workspace_id="wsp_A", required_scope="ingest") is None
    # wsp_B token survives
    assert store.verify(t3, required_workspace_id="wsp_B", required_scope="query") is not None


def test_cors_loopback_default() -> None:
    allowed = build_cors_allow_list()
    assert "http://127.0.0.1" in allowed
    assert "http://localhost" in allowed


def test_cors_wildcard_forbidden() -> None:
    with pytest.raises(ValueError, match="wildcard"):
        build_cors_allow_list(["*"])


def test_cors_extra_https_allowed() -> None:
    allowed = build_cors_allow_list(["https://example.com"])
    assert "https://example.com" in allowed


def test_cors_non_loopback_http_forbidden() -> None:
    with pytest.raises(ValueError):
        build_cors_allow_list(["http://evil.example.com"])


def test_plaintext_never_stored() -> None:
    """Token plaintext must not appear in the store internals."""
    store = LocalTokenStore()
    token = store.issue(workspace_id="wsp_A", scopes=["query"])
    all_values = str(store._tokens)
    assert token not in all_values
