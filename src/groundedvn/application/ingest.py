"""Ingestion application service with complete-snapshot + atomic pointer."""

from __future__ import annotations

import hashlib
from pathlib import Path

from typing import Any

from groundedvn.adapters.local_files import LocalFileSourceStore
from groundedvn.domain.errors import TombstoneError, ValidationError
from groundedvn.domain.models import (
    IndexManifest,
    IndexStateEvent,
    LocalIngestionRecord,
    SourceRevision,
    chunker_config_sha256,
    new_ulid,
    sha256_hex,
    source_manifest_sha256,
    utcnow,
)
from groundedvn.ingestion.chunk import chunk_document
from groundedvn.ingestion.parsers import markdown as markdown_parser
from groundedvn.ingestion.parsers import text as text_parser
from groundedvn.ingestion.parsers.pdf import PdfParseError, parse_pdf
from groundedvn.ingestion.validation import (
    detect_media_type,
    validate_content_bytes,
    validate_filename,
)
from groundedvn.retrieval.hybrid import HybridIndexFacade
from groundedvn.settings import BaselineConfig


def _parse_content(content: bytes, media_type: str) -> tuple[str, str, str]:
    """Return (canonical_text, parser_name, parser_version)."""
    if media_type == "text/markdown":
        return (
            markdown_parser.parse_markdown(content),
            markdown_parser.PARSER_NAME,
            markdown_parser.PARSER_VERSION,
        )
    if media_type == "application/pdf":
        try:
            text = parse_pdf(content, content_type="application/pdf")
        except PdfParseError as exc:
            raise ValidationError(str(exc)) from exc
        return text, "groundedvn-pdf-v1", "1.0.0"
    return (
        text_parser.parse_text(content),
        text_parser.PARSER_NAME,
        text_parser.PARSER_VERSION,
    )


class IngestService:
    def __init__(
        self,
        *,
        metadata: Any,
        sources: LocalFileSourceStore,
        config: BaselineConfig,
        created_by: str = "local-operator",
        index_facade: HybridIndexFacade | None = None,
    ) -> None:
        self.metadata = metadata
        self.sources = sources
        self.config = config
        self.created_by = created_by
        self.index_facade = index_facade

    async def ingest_file(
        self,
        path: Path,
        *,
        workspace_id: str | None = None,
        document_id: str | None = None,
        revision_id: str | None = None,
        language: str = "unknown",
        title: str | None = None,
        idempotency_key: str | None = None,
    ) -> IndexManifest:
        workspace_id = workspace_id or self.config.workspace.workspace_id
        filename = validate_filename(path.name)
        content = path.read_bytes()
        media_type = detect_media_type(filename)
        validate_content_bytes(content, media_type=media_type)
        content_hash = sha256_hex(content)
        idempotency_key = idempotency_key or f"{workspace_id}:{content_hash}:{filename}"
        existing = await self.metadata.find_local_ingestion_by_idempotency_key(idempotency_key)
        if existing is not None and existing.status == "published" and existing.index_version:
            return await self.metadata.get_manifest(existing.index_version)

        document_id = document_id or new_ulid("doc")
        revision_id = revision_id or new_ulid("rev")
        if await self.metadata.is_tombstoned(workspace_id, revision_id):
            raise TombstoneError("revision is tombstoned")

        prior_index = await self.metadata.get_active_index_version(workspace_id)

        canonical, parser_name, parser_version = _parse_content(content, media_type)

        revision = SourceRevision(
            workspace_id=workspace_id,
            document_id=document_id,
            revision_id=revision_id,
            source_id=f"src_{content_hash[:24]}",
            filename=filename,
            media_type=media_type,
            content_sha256=content_hash,
            byte_size=len(content),
            parser_name=parser_name,
            parser_version=parser_version,
            created_at=utcnow(),
            created_by=self.created_by,
            status="quarantined",
        )
        record = LocalIngestionRecord(
            record_id=new_ulid("job"),
            idempotency_key=idempotency_key,
            workspace_id=workspace_id,
            revision_id=revision_id,
            index_version=None,
            status="processing",
            started_at=utcnow(),
            finished_at=None,
            error_code=None,
        )
        await self.metadata.save_local_ingestion(record)
        await self.sources.put_quarantined(revision, content)
        await self.metadata.save_revision(revision)

        chunks = chunk_document(
            canonical_text=canonical,
            workspace_id=workspace_id,
            document_id=document_id,
            revision_id=revision_id,
            source_ref=revision.source_id,
            title=title or filename,
            language=language,
            words=self.config.chunker.words,
            overlap_words=self.config.chunker.overlap_words,
            chunker_version=self.config.chunker.version,
        )
        if not chunks:
            raise ValidationError("no chunks produced")

        active = await self.metadata.get_active_revision_ids(workspace_id)
        kept: list[str] = []
        superseded: list[str] = []
        for rid in active:
            if await self.metadata.is_tombstoned(workspace_id, rid):
                continue
            prev = await self.metadata.get_revision(rid)
            if prev is None or prev.status == "deleted":
                continue
            if prev.document_id == document_id:
                superseded.append(rid)
                continue
            kept.append(rid)
        new_revision_ids = sorted({*kept, revision_id})

        all_chunks = []
        document_ids: set[str] = set()
        for rid in new_revision_ids:
            if rid == revision_id:
                all_chunks.extend(chunks)
                document_ids.add(document_id)
                continue
            prev = await self.metadata.get_revision(rid)
            if prev is None or prev.status == "deleted":
                continue
            raw = await self.sources.read(rid)
            text, _, _ = _parse_content(raw, prev.media_type)
            rebuilt = chunk_document(
                canonical_text=text,
                workspace_id=workspace_id,
                document_id=prev.document_id,
                revision_id=prev.revision_id,
                source_ref=prev.source_id,
                title=prev.filename,
                language=language,
                words=self.config.chunker.words,
                overlap_words=self.config.chunker.overlap_words,
                chunker_version=self.config.chunker.version,
            )
            all_chunks.extend(rebuilt)
            document_ids.add(prev.document_id)

        index_version = new_ulid("idx")
        report = {
            "chunk_count": len(all_chunks),
            "document_count": len(document_ids),
            "revision_ids": new_revision_ids,
        }
        report_bytes = repr(sorted(report.items())).encode()
        report_sha = sha256_hex(report_bytes)
        dense_id = None
        dense_rev = None
        dense_dim = None
        if self.index_facade is not None and self.index_facade.encoder is not None:
            dense_id = self.index_facade.encoder.model_id
            dense_rev = self.index_facade.encoder.model_revision
            dense_dim = self.index_facade.encoder.dimension
        elif self.config.dense.enabled:
            dense_id = self.config.dense.model_id
            dense_rev = self.config.dense.model_revision
            dense_dim = self.config.dense.dimension

        manifest = IndexManifest(
            index_version=index_version,
            physical_collection=None,
            workspace_id=workspace_id,
            pipeline_version=self.config.pipeline_version,
            created_at=utcnow(),
            source_revision_ids=new_revision_ids,
            source_manifest_sha256=source_manifest_sha256(new_revision_ids),
            document_count=len(document_ids),
            chunk_count=len(all_chunks),
            dense_model_id=dense_id,
            dense_model_revision=dense_rev,
            dense_dimension=dense_dim,
            sparse_model_id=self.config.lexical.analyzer_id,
            sparse_model_revision="1.0.0",
            chunker_config_sha256=chunker_config_sha256(
                words=self.config.chunker.words,
                overlap_words=self.config.chunker.overlap_words,
                version=self.config.chunker.version,
            ),
            payload_schema_version="1",
            verification_report_ref=f"vrf_{report_sha[:24]}",
            verification_report_sha256=report_sha,
        )

        writer = self.index_facade or self.metadata
        await writer.write_complete_staging_snapshot(manifest, all_chunks)
        verification = await writer.verify(index_version)
        if not verification.passed:
            record.status = "failed"
            record.error_code = "verification_failed"
            record.finished_at = utcnow()
            await self.metadata.save_local_ingestion(record)
            if self.index_facade is not None:
                await self.index_facade.drop_failed_staging(index_version)
            # Failed build leaves prior metadata pointer unchanged.
            after = await self.metadata.get_active_index_version(workspace_id)
            if after != prior_index:
                raise ValidationError("failed build mutated active pointer")
            raise ValidationError(f"index verification failed: {verification.failures}")

        revision.status = "verified"
        await self.metadata.save_revision(revision)
        await self.metadata.append_index_state(
            IndexStateEvent(
                index_version=index_version,
                state="verified",
                observed_at=utcnow(),
                reason="verification passed",
                actor_id="system",
            )
        )

        if self.config.aliases.enabled:
            # S4-ALIASES: leave candidate verified; activation is a separate step.
            record.status = "verified"
            record.index_version = index_version
            record.finished_at = utcnow()
            await self.metadata.save_local_ingestion(record)
            return manifest

        await self.metadata.publish_verified_snapshot(
            workspace_id,
            index_version,
            new_active_revision_ids=new_revision_ids,
            superseded_revision_ids=sorted(set(superseded)),
        )
        revision.status = "active"
        await self.metadata.save_revision(revision)
        record.status = "published"
        record.index_version = index_version
        record.finished_at = utcnow()
        await self.metadata.save_local_ingestion(record)
        return manifest

    async def ingest_bytes(
        self,
        *,
        filename: str,
        content: bytes,
        workspace_id: str | None = None,
        document_id: str | None = None,
        revision_id: str | None = None,
        language: str = "unknown",
        title: str | None = None,
        idempotency_key: str | None = None,
    ) -> IndexManifest:
        from tempfile import TemporaryDirectory

        with TemporaryDirectory(prefix="groundedvn-upload-") as tmp:
            path = Path(tmp) / filename
            path.write_bytes(content)
            return await self.ingest_file(
                path,
                workspace_id=workspace_id,
                document_id=document_id,
                revision_id=revision_id,
                language=language,
                title=title,
                idempotency_key=idempotency_key,
            )

    async def ingest_directory(self, directory: Path, **kwargs: object) -> list[IndexManifest]:
        manifests: list[IndexManifest] = []
        for path in sorted(directory.rglob("*")):
            if not path.is_file():
                continue
            if path.suffix.lower() not in {".txt", ".text", ".md", ".markdown", ".pdf"}:
                continue
            manifests.append(await self.ingest_file(path, **kwargs))  # type: ignore[arg-type]
        return manifests


def content_fingerprint(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()
