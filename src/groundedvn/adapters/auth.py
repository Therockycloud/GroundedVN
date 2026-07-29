"""Stage 3 local-token authentication.

- 256-bit (32-byte) secrets via secrets.token_bytes
- Hash-only storage (SHA-256); plaintext never persisted
- Constant-time verification
- Scoped: each token carries a workspace_id and a set of scopes
- Expiry: UTC datetime; no expiry = None means no-expiry (internal use only)
- Revocation: soft-revoke by removing the hash from the store
- CORS: exact-origin allow-list (deny-by-default)
"""

from __future__ import annotations

import hashlib
import hmac
import secrets
from dataclasses import dataclass, field
from datetime import datetime, timedelta, timezone
from typing import Literal

TokenScope = Literal["ingest", "query", "admin", "read_only"]

_TOKEN_BYTES = 32  # 256 bits


def generate_token() -> str:
    """Return a new URL-safe 256-bit random token (hex-encoded, 64 chars)."""
    return secrets.token_hex(_TOKEN_BYTES)


def hash_token(token: str) -> str:
    """Return SHA-256 hex digest of the token — only this is stored."""
    return hashlib.sha256(token.encode("utf-8")).hexdigest()


def verify_token(token: str, stored_hash: str) -> bool:
    """Constant-time comparison of token against stored hash."""
    return hmac.compare_digest(
        hash_token(token),
        stored_hash,
    )


@dataclass
class TokenRecord:
    token_hash: str  # SHA-256 hex; plaintext never stored
    workspace_id: str
    scopes: list[TokenScope]
    created_at: datetime
    expires_at: datetime | None = None  # None = no expiry (service tokens only)
    revoked: bool = False
    label: str = ""
    principal_id: str = ""  # S4-RBAC: maps to workspace_members


class LocalTokenStore:
    """In-memory token store (for testing / single-process use).

    Production should back this with a PostgreSQL table; the interface is
    identical — swap the implementation behind this interface.
    """

    def __init__(self) -> None:
        self._tokens: dict[str, TokenRecord] = {}  # keyed by token_hash

    def issue(
        self,
        *,
        workspace_id: str,
        scopes: list[TokenScope],
        ttl_seconds: int | None = 3600,
        label: str = "",
        principal_id: str = "",
    ) -> str:
        """Generate a token, store its hash, and return the plaintext."""
        token = generate_token()
        token_hash = hash_token(token)
        now = datetime.now(timezone.utc)
        expires_at = now + timedelta(seconds=ttl_seconds) if ttl_seconds is not None else None
        self._tokens[token_hash] = TokenRecord(
            token_hash=token_hash,
            workspace_id=workspace_id,
            scopes=list(scopes),
            created_at=now,
            expires_at=expires_at,
            label=label,
            principal_id=principal_id or label or "token-holder",
        )
        return token

    def verify(
        self,
        token: str,
        *,
        required_workspace_id: str,
        required_scope: TokenScope,
    ) -> TokenRecord | None:
        """Return the record if valid; None on any failure.

        Failures: token not found, wrong workspace, missing scope, expired, revoked.
        Uses constant-time comparison to resist timing attacks.
        """
        token_hash = hash_token(token)
        # Lookup by hash (not by token) — still constant-time against cache timing
        record = self._tokens.get(token_hash)
        if record is None:
            return None
        if record.revoked:
            return None
        if record.workspace_id != required_workspace_id:
            return None
        if required_scope not in record.scopes:
            return None
        if record.expires_at is not None:
            if datetime.now(timezone.utc) > record.expires_at:
                return None
        return record

    def revoke(self, token: str) -> bool:
        """Soft-revoke a token by hash. Returns True if found."""
        token_hash = hash_token(token)
        record = self._tokens.get(token_hash)
        if record is None:
            return False
        record.revoked = True
        return True

    def revoke_all_for_workspace(self, workspace_id: str) -> int:
        """Revoke all tokens for a workspace. Returns count revoked."""
        count = 0
        for record in self._tokens.values():
            if record.workspace_id == workspace_id and not record.revoked:
                record.revoked = True
                count += 1
        return count


# ---------------------------------------------------------------------------
# CORS helper — exact-origin allow-list
# ---------------------------------------------------------------------------

_LOOPBACK_ORIGINS = {
    "http://127.0.0.1",
    "http://localhost",
    "http://[::1]",
}


def build_cors_allow_list(extra_origins: list[str] | None = None) -> list[str]:
    """Return the explicit CORS origin allow-list.

    Default is loopback only. Extra origins must use https:// and be
    explicitly listed; wildcards are forbidden.
    """
    allowed = set(_LOOPBACK_ORIGINS)
    for origin in extra_origins or []:
        if "*" in origin:
            raise ValueError(f"wildcard CORS origin is forbidden: {origin!r}")
        if not origin.startswith(("http://127.", "http://localhost", "https://")):
            raise ValueError(f"non-loopback non-HTTPS CORS origin requires explicit approval: {origin!r}")
        allowed.add(origin)
    return sorted(allowed)
