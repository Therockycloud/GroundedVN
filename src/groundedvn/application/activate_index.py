"""S4-ALIASES: verified candidate activation via atomic alias switch."""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Protocol

from groundedvn.domain.errors import ConflictError, NotFoundError, ValidationError
from groundedvn.domain.models import IndexManifest, IndexStateEvent, utcnow
from groundedvn.ports.persistence import MetadataStore
from groundedvn.settings import BaselineConfig


class AliasIndexStore(Protocol):
    async def switch_alias(self, workspace_id: str, index_version: str) -> None: ...

    async def rollback_alias(self, workspace_id: str) -> str: ...


@dataclass
class AliasBook:
    """Tracks active and prior targets per workspace (local reference)."""

    active: dict[str, str] = field(default_factory=dict)
    prior: dict[str, str] = field(default_factory=dict)


@dataclass
class ActivationResult:
    workspace_id: str
    index_version: str
    prior_index_version: str | None
    rolled_back: bool = False


class ActivateIndexService:
    def __init__(
        self,
        *,
        metadata: MetadataStore,
        config: BaselineConfig,
        dense_index: AliasIndexStore | None = None,
        alias_book: AliasBook | None = None,
    ) -> None:
        self.metadata = metadata
        self.config = config
        self.dense_index = dense_index
        self.alias_book = alias_book or AliasBook()

    async def _precheck(self, workspace_id: str, index_version: str) -> IndexManifest:
        try:
            manifest = await self.metadata.get_manifest(index_version)
        except Exception as exc:
            raise ValidationError(f"candidate missing: {index_version}") from exc
        if manifest.workspace_id != workspace_id:
            raise NotFoundError("index not found in workspace")
        if not manifest.source_manifest_sha256:
            raise ValidationError("manifest hash missing")
        if manifest.document_count < 0 or manifest.chunk_count < 0:
            raise ValidationError("invalid manifest counts")
        active = await self.metadata.get_active_index_version(workspace_id)
        if active == index_version:
            raise ConflictError("index already active")

        verification = await self.metadata.verify(index_version)
        refuse_bad_candidate(
            verification_passed=verification.passed,
            failures=verification.failures,
        )
        if verification.expected_source_manifest_sha256 != manifest.source_manifest_sha256:
            raise ValidationError("manifest hash mismatch vs verification report")
        return manifest

    async def activate(
        self,
        *,
        workspace_id: str,
        index_version: str,
        actor: str = "operator",
    ) -> ActivationResult:
        if not self.config.aliases.enabled:
            raise ConflictError("alias activation is disabled")
        await self._precheck(workspace_id, index_version)
        prior = await self.metadata.get_active_index_version(workspace_id)

        if self.dense_index is not None:
            await self.dense_index.switch_alias(workspace_id, index_version)
        await self.metadata.switch_alias(workspace_id, index_version)

        if prior:
            self.alias_book.prior[workspace_id] = prior
        self.alias_book.active[workspace_id] = index_version

        await self.metadata.append_index_state(
            IndexStateEvent(
                index_version=index_version,
                state="published",
                observed_at=utcnow(),
                reason=f"alias activated by {actor}",
                actor_id=actor,
            )
        )
        if prior:
            await self.metadata.append_index_state(
                IndexStateEvent(
                    index_version=prior,
                    state="retired",
                    observed_at=utcnow(),
                    reason=f"replaced by {index_version}",
                    actor_id=actor,
                )
            )
        return ActivationResult(
            workspace_id=workspace_id,
            index_version=index_version,
            prior_index_version=prior,
        )

    async def rollback(self, *, workspace_id: str, actor: str = "operator") -> ActivationResult:
        if not self.config.aliases.enabled:
            raise ConflictError("alias activation is disabled")
        prior = self.alias_book.prior.get(workspace_id)
        if not prior and hasattr(self.metadata, "get_prior_alias_target"):
            prior = self.metadata.get_prior_alias_target(workspace_id)  # type: ignore[attr-defined]
        if not prior:
            raise ConflictError("no prior alias target to roll back to")
        if self.dense_index is not None:
            await self.dense_index.rollback_alias(workspace_id)
        result = await self.activate(
            workspace_id=workspace_id,
            index_version=prior,
            actor=actor,
        )
        result.rolled_back = True
        return result


def refuse_bad_candidate(*, verification_passed: bool, failures: list[str]) -> None:
    if not verification_passed:
        raise ValidationError(f"bad candidate cannot activate: {failures}")
