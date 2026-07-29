"""Persistence port signatures."""

from __future__ import annotations

from typing import Protocol

from groundedvn.domain.models import (
    Chunk,
    IndexManifest,
    IndexStateEvent,
    IndexVerification,
    LocalIngestionRecord,
    PurgeVerification,
    SearchHit,
    SourceRevision,
)
from groundedvn.ports.retrieval import DenseSearchRequest, SparseSearchRequest


class IndexStore(Protocol):
    async def write_complete_staging_snapshot(
        self,
        manifest: IndexManifest,
        chunks: list[Chunk],
    ) -> None: ...

    async def verify(self, index_version: str) -> IndexVerification: ...

    async def search_sparse(self, request: SparseSearchRequest) -> list[SearchHit]: ...

    async def search_dense(self, request: DenseSearchRequest) -> list[SearchHit]: ...

    async def purge_revision_from_all_snapshots(
        self,
        workspace_id: str,
        revision_id: str,
    ) -> PurgeVerification: ...

    async def switch_alias(self, workspace_id: str, index_version: str) -> None: ...


class MetadataStore(Protocol):
    async def get_active_revision_ids(self, workspace_id: str) -> list[str]: ...

    async def get_active_index_version(self, workspace_id: str) -> str | None: ...

    async def get_manifest(self, index_version: str) -> IndexManifest: ...

    async def find_local_ingestion_by_idempotency_key(
        self,
        key: str,
    ) -> LocalIngestionRecord | None: ...

    async def save_local_ingestion(self, record: LocalIngestionRecord) -> None: ...

    async def save_manifest(self, manifest: IndexManifest) -> None: ...

    async def append_index_state(self, event: IndexStateEvent) -> None: ...

    async def get_latest_index_state(self, index_version: str) -> IndexStateEvent: ...

    async def publish_verified_snapshot(
        self,
        workspace_id: str,
        index_version: str,
        new_active_revision_ids: list[str],
        superseded_revision_ids: list[str],
    ) -> None: ...

    async def write_deletion_tombstone(self, workspace_id: str, revision_id: str) -> None: ...

    async def is_tombstoned(self, workspace_id: str, revision_id: str) -> bool: ...

    async def list_manifests_containing_revision(
        self,
        workspace_id: str,
        revision_id: str,
    ) -> list[IndexManifest]: ...

    async def mark_deletion_verified(
        self,
        workspace_id: str,
        revision_id: str,
        verification: PurgeVerification,
    ) -> None: ...

    async def save_revision(self, revision: SourceRevision) -> None: ...

    async def get_revision(self, revision_id: str) -> SourceRevision | None: ...

    async def list_revisions(self, workspace_id: str) -> list[SourceRevision]: ...


class SourceStore(Protocol):
    async def put_quarantined(self, revision: SourceRevision, content: bytes) -> str: ...

    async def read(self, revision_id: str) -> bytes: ...

    async def delete(self, revision_id: str) -> None: ...

    async def exists(self, revision_id: str) -> bool: ...
