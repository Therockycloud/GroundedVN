"""GroundedVN Stage 0 CLI."""

from __future__ import annotations

import asyncio
import json
from pathlib import Path
from typing import Any

import typer

from groundedvn.adapters.local_files import LocalFileSourceStore
from groundedvn.adapters.sqlite import SqliteStore
from groundedvn.application.delete_data import DeleteService
from groundedvn.application.ingest import IngestService
from groundedvn.application.query import QueryService
from groundedvn.domain.models import SearchRequest
from groundedvn.settings import load_config

app = typer.Typer(add_completion=False, no_args_is_help=True, help="GroundedVN Stage 0 CLI")


def _run(coro: Any) -> Any:
    return asyncio.run(coro)


def _stores(config_path: Path) -> tuple[Any, SqliteStore, LocalFileSourceStore]:
    config = load_config(config_path)
    metadata = SqliteStore(config.paths.sqlite_path, index_root=config.paths.index_root)
    sources = LocalFileSourceStore(config.paths.source_root)
    return config, metadata, sources


@app.command()
def ingest(
    path: Path = typer.Argument(..., exists=True, readable=True),
    config: Path = typer.Option(Path("configs/baseline.yaml"), "--config"),
    language: str = typer.Option("unknown", "--language"),
    workspace_id: str | None = typer.Option(None, "--workspace-id"),
) -> None:
    """Ingest a file or directory of Markdown/plain-text documents."""

    cfg, metadata, sources = _stores(config)
    service = IngestService(metadata=metadata, sources=sources, config=cfg)
    if path.is_dir():
        manifests = _run(
            service.ingest_directory(path, language=language, workspace_id=workspace_id)
        )
        typer.echo(json.dumps([m.model_dump(mode="json") for m in manifests], indent=2))
    else:
        manifest = _run(service.ingest_file(path, language=language, workspace_id=workspace_id))
        typer.echo(manifest.model_dump_json(indent=2))


@app.command()
def search(
    query: str = typer.Argument(...),
    config: Path = typer.Option(Path("configs/baseline.yaml"), "--config"),
    limit: int = typer.Option(10, "--limit", min=1, max=50),
    workspace_id: str | None = typer.Option(None, "--workspace-id"),
) -> None:
    """Run lexical BM25 search against the active local index."""

    cfg, metadata, _sources = _stores(config)
    service = QueryService(metadata=metadata, config=cfg)
    response = _run(
        service.search(SearchRequest(query=query, limit=limit), workspace_id=workspace_id)
    )
    typer.echo(response.model_dump_json(indent=2))


@app.command()
def evaluate(
    config: Path = typer.Option(Path("configs/baseline.yaml"), "--config"),
    suite: str = typer.Option("groundedvn-bilingual-v1-pilot", "--suite"),
    split: str = typer.Option("dev", "--split"),
    output_dir: Path = typer.Option(
        Path("artifacts/private/evidence/stage-0"),
        "--output-dir",
    ),
) -> None:
    """Run Stage 0 retrieval evaluation (approved cases only)."""

    from evaluation.runner import run_evaluation

    result = run_evaluation(
        config_path=config,
        suite_id=suite,
        split=split,
        output_dir=output_dir,
    )
    typer.echo(json.dumps(result, indent=2))


@app.command("verify-data")
def verify_data(
    suite: str = typer.Option("groundedvn-bilingual-v1-pilot", "--suite"),
) -> None:
    """Verify dataset hashes and pending-exclusion rules."""

    from evaluation.datasets.groundedvn_bilingual import verify_pack

    report = verify_pack(suite_id=suite)
    typer.echo(json.dumps(report, indent=2))
    if not report.get("passed", False):
        raise typer.Exit(code=1)


@app.command()
def delete_revision(
    revision_id: str = typer.Argument(...),
    config: Path = typer.Option(Path("configs/baseline.yaml"), "--config"),
    workspace_id: str | None = typer.Option(None, "--workspace-id"),
) -> None:
    """Delete a revision with tombstone and purge verification."""

    cfg, metadata, sources = _stores(config)
    service = DeleteService(metadata=metadata, sources=sources)
    ws = workspace_id or cfg.workspace.workspace_id
    verification = _run(service.delete_revision(workspace_id=ws, revision_id=revision_id))
    typer.echo(verification.model_dump_json(indent=2))


@app.callback()
def main() -> None:
    """GroundedVN CLI."""


if __name__ == "__main__":
    app()
