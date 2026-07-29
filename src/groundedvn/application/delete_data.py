"""Deletion / purge application service."""

from __future__ import annotations

from groundedvn.adapters.local_files import LocalFileSourceStore
from groundedvn.adapters.sqlite import SqliteStore
from groundedvn.domain.errors import NotFoundError
from groundedvn.domain.models import PurgeVerification, utcnow


class DeleteService:
    def __init__(
        self,
        *,
        metadata: SqliteStore,
        sources: LocalFileSourceStore,
    ) -> None:
        self.metadata = metadata
        self.sources = sources

    async def delete_revision(
        self,
        *,
        workspace_id: str,
        revision_id: str,
    ) -> PurgeVerification:
        revision = await self.metadata.get_revision(revision_id)
        if revision is None:
            raise NotFoundError(f"revision not found: {revision_id}")
        if revision.workspace_id != workspace_id:
            raise NotFoundError(f"revision not found in workspace: {revision_id}")

        await self.metadata.write_deletion_tombstone(workspace_id, revision_id)
        if await self.sources.exists(revision_id):
            await self.sources.delete(revision_id)
        verification = await self.metadata.purge_revision_from_all_snapshots(
            workspace_id,
            revision_id,
        )
        verification.document_id = revision.document_id
        verification.source_sha256 = revision.content_sha256
        verification.source_absent = not await self.sources.exists(revision_id)
        verification.finished_at = utcnow()
        verification.passed = (
            verification.source_absent
            and verification.metadata_tombstoned
            and verification.snapshot_residue_count == 0
            and not verification.failures
        )
        await self.metadata.mark_deletion_verified(workspace_id, revision_id, verification)
        return verification
