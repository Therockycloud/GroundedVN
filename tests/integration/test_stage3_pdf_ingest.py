"""Stage 3 PDF ingestion integration via IngestService."""

from __future__ import annotations

from pathlib import Path

import pytest

from groundedvn.adapters.local_files import LocalFileSourceStore
from groundedvn.adapters.sqlite import SqliteStore
from groundedvn.application.ingest import IngestService
from groundedvn.domain.errors import ValidationError
from groundedvn.ingestion.validation import detect_media_type, validate_content_bytes
from groundedvn.settings import BaselineConfig, PathSettings


def test_detect_pdf_media_type() -> None:
    assert detect_media_type("doc.pdf") == "application/pdf"


def test_reject_fake_pdf_bytes() -> None:
    with pytest.raises(ValidationError, match="magic"):
        validate_content_bytes(b"not a pdf", media_type="application/pdf")


@pytest.mark.asyncio
async def test_ingest_rejects_hostile_pdf(tmp_path: Path) -> None:
    cfg = BaselineConfig(
        paths=PathSettings(
            data_dir=tmp_path,
            sqlite_path=tmp_path / "m.sqlite3",
            source_root=tmp_path / "sources",
            index_root=tmp_path / "indexes",
        )
    )
    store = SqliteStore(cfg.paths.sqlite_path, index_root=cfg.paths.index_root)
    sources = LocalFileSourceStore(cfg.paths.source_root)
    ingest = IngestService(metadata=store, sources=sources, config=cfg)
    with pytest.raises(ValidationError):
        await ingest.ingest_bytes(
            filename="bomb.pdf",
            content=b"%PDF-1.4\nGARBAGE",
            workspace_id=cfg.workspace.workspace_id,
        )
