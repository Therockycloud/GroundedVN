"""Evaluation runner for Stage 0 lexical baseline."""

from __future__ import annotations

import asyncio
import platform
import subprocess
import tempfile
import time
from pathlib import Path
from typing import Any, Literal

from evaluation.datasets.groundedvn_bilingual import (
    DEFAULT_MANIFEST,
    DEFAULT_PACK,
    derive_relevant_chunk_ids,
    load_cases,
    load_documents,
    load_manifest,
    sha256_file,
)
from evaluation.metrics.retrieval import aggregate_by_case_type
from evaluation.reports import write_json, write_jsonl
from evaluation.schemas import EvaluationRunSummary, RetrievalPredictionRow
from groundedvn.adapters.local_files import LocalFileSourceStore
from groundedvn.adapters.sqlite import SqliteStore
from groundedvn.application.ingest import IngestService
from groundedvn.application.query import QueryService
from groundedvn.domain.errors import SplitDeniedError
from groundedvn.domain.models import SearchRequest, new_ulid, sha256_hex, utcnow
from groundedvn.settings import load_config

DIRECTIONAL = {"vi_to_vi", "en_to_en", "vi_to_en", "en_to_vi"}


def _git_head() -> str:
    try:
        return subprocess.check_output(
            ["git", "rev-parse", "HEAD"],
            text=True,
            stderr=subprocess.DEVNULL,
        ).strip()
    except Exception:
        return "unknown"


def _dirty_patch_sha256() -> str | None:
    try:
        diff = subprocess.check_output(["git", "diff", "HEAD"], stderr=subprocess.DEVNULL)
        if not diff.strip():
            status = subprocess.check_output(
                ["git", "status", "--porcelain"],
                stderr=subprocess.DEVNULL,
            )
            if not status.strip():
                return None
            diff = status
        return sha256_hex(diff)
    except Exception:
        return "unavailable"


def run_evaluation(
    *,
    config_path: Path,
    suite_id: str,
    split: str,
    output_dir: Path,
) -> dict[str, Any]:
    if split == "test":
        raise SplitDeniedError("test split access is denied for default Stage 0 evaluation")

    config = load_config(config_path)
    manifest = load_manifest(DEFAULT_MANIFEST)
    if suite_id != manifest.suite_id:
        raise ValueError(f"suite mismatch: {suite_id} != {manifest.suite_id}")

    documents = {d.document_id: d for d in load_documents(DEFAULT_PACK)}
    approved_cases = load_cases(pack_dir=DEFAULT_PACK, split=split, approved_only=True)
    all_dev = load_cases(pack_dir=DEFAULT_PACK, split=split, approved_only=False)
    pending_cases = [c for c in all_dev if c.review_status == "pending"]
    rejected_cases = [c for c in all_dev if c.review_status == "rejected"]
    pending_count = len(pending_cases) + len(rejected_cases)

    run_id = new_ulid("evr")
    output_dir.mkdir(parents=True, exist_ok=True)
    started = utcnow()

    # Build an ephemeral index from pack documents for reproducibility.
    with tempfile.TemporaryDirectory(prefix="groundedvn-eval-") as tmp:
        tmp_path = Path(tmp)
        sqlite_path = tmp_path / "metadata.sqlite3"
        source_root = tmp_path / "sources"
        index_root = tmp_path / "indexes"
        metadata = SqliteStore(sqlite_path, index_root=index_root)
        sources = LocalFileSourceStore(source_root)
        # Point config paths at temp dirs without mutating shared defaults deeply
        config.paths.sqlite_path = sqlite_path
        config.paths.source_root = source_root
        config.paths.index_root = index_root
        ingest = IngestService(metadata=metadata, sources=sources, config=config)
        query = QueryService(metadata=metadata, config=config)

        doc_dir = tmp_path / "docs"
        doc_dir.mkdir()
        for doc in documents.values():
            path = doc_dir / doc.filename
            path.write_text(doc.text, encoding="utf-8")
            asyncio.run(
                ingest.ingest_file(
                    path,
                    workspace_id=config.workspace.workspace_id,
                    document_id=doc.document_id,
                    language=doc.language,
                    title=doc.title,
                )
            )

        index_version = (
            asyncio.run(metadata.get_active_index_version(config.workspace.workspace_id)) or "none"
        )

        predictions: list[dict[str, Any]] = []
        metric_rows: list[dict[str, object]] = []
        failures: list[dict[str, Any]] = []

        # Record pending/rejected as skipped — never scored.
        for case in [*pending_cases, *rejected_cases]:
            pred = RetrievalPredictionRow(
                evaluation_run_id=run_id,
                case_id=case.case_id,
                opaque_pipeline_label="R0",
                ranked_chunk_ids=[],
                ranked_document_ids=[],
                relevant_chunk_ids=[],
                fragmented=False,
                latency_ms=0.0,
                status="skipped_pending",
                error_code=None,
            )
            predictions.append(pred.model_dump(mode="json"))

        for case in approved_cases:
            relevant_chunks, fragmented = derive_relevant_chunk_ids(
                case,
                documents,
                words=config.chunker.words,
                overlap_words=config.chunker.overlap_words,
                chunker_version=config.chunker.version,
                workspace_id=config.workspace.workspace_id,
            )
            t0 = time.perf_counter()
            try:
                response = asyncio.run(
                    query.search(
                        SearchRequest(query=case.query, limit=config.evaluation.top_k),
                        workspace_id=config.workspace.workspace_id,
                    )
                )
                latency = (time.perf_counter() - t0) * 1000.0
                ranked_chunk_ids = [h.chunk_id for h in response.hits]
                ranked_document_ids = [h.document_id for h in response.hits]
                status: Literal["ok", "empty"] = "ok" if response.hits else "empty"
                # Score by document IDs for Stage 0 until revision-aligned ingest is used.
                relevant_docs = set(case.gold_document_ids)
                if case.case_type in DIRECTIONAL and not case.should_abstain:
                    metric_rows.append(
                        {
                            "case_type": case.case_type,
                            "ranked_ids": ranked_document_ids,
                            "relevant_ids": relevant_docs,
                        }
                    )
                pred = RetrievalPredictionRow(
                    evaluation_run_id=run_id,
                    case_id=case.case_id,
                    opaque_pipeline_label="R0",
                    ranked_chunk_ids=ranked_chunk_ids,
                    ranked_document_ids=ranked_document_ids,
                    relevant_chunk_ids=relevant_chunks,
                    fragmented=fragmented,
                    latency_ms=latency,
                    status=status,
                    error_code=None,
                )
            except Exception as exc:  # noqa: BLE001 - capture per-case failure
                latency = (time.perf_counter() - t0) * 1000.0
                pred = RetrievalPredictionRow(
                    evaluation_run_id=run_id,
                    case_id=case.case_id,
                    opaque_pipeline_label="R0",
                    ranked_chunk_ids=[],
                    ranked_document_ids=[],
                    relevant_chunk_ids=relevant_chunks,
                    fragmented=fragmented,
                    latency_ms=latency,
                    status="error",
                    error_code=type(exc).__name__,
                )
                failures.append({"case_id": case.case_id, "error": str(exc)})
                if case.case_type in DIRECTIONAL and not case.should_abstain:
                    metric_rows.append(
                        {
                            "case_type": case.case_type,
                            "ranked_ids": [],
                            "relevant_ids": set(case.gold_document_ids),
                        }
                    )
            predictions.append(pred.model_dump(mode="json"))

        metrics = aggregate_by_case_type(metric_rows, k=config.evaluation.top_k)
        metrics["pending_excluded_count"] = pending_count
        metrics["approved_scored_count"] = len(approved_cases)
        metrics["note"] = (
            "Pending/rejected rows are excluded from scoring. "
            "Stage 0 AI drafts remain review_status=pending until human approval."
        )

        finished = utcnow()
        suite_sha = sha256_file(DEFAULT_MANIFEST)
        pipeline_sha = sha256_hex(config_path.read_bytes())
        pred_path = output_dir / "predictions.jsonl"
        metrics_path = output_dir / "metrics.json"
        failures_path = output_dir / "failures.jsonl"
        write_jsonl(pred_path, predictions)
        write_json(metrics_path, metrics)
        write_jsonl(failures_path, failures)

        summary = EvaluationRunSummary(
            evaluation_run_id=run_id,
            suite_id=suite_id,
            suite_sha256=suite_sha,
            split="dev",
            pipeline_config_sha256=pipeline_sha,
            model_revisions={"sparse": config.lexical.analyzer_id},
            index_version=index_version,
            hardware_profile={
                "platform": platform.platform(),
                "python": platform.python_version(),
                "machine": platform.machine(),
            },
            started_at=started,
            finished_at=finished,
            random_seed=20260728,
            prediction_ref=str(pred_path),
            metrics_ref=str(metrics_path),
            status="passed",
            source_commit_sha=_git_head(),
            dirty_patch_sha256=_dirty_patch_sha256(),
            test_consumption_id=None,
            scored_case_count=len(approved_cases),
            pending_excluded_count=pending_count,
        )
        write_json(output_dir / "evaluation-summary.json", summary.model_dump(mode="json"))
        (output_dir / "evaluation-run-id.txt").write_text(run_id + "\n", encoding="utf-8")
        return {
            "evaluation_run_id": run_id,
            "scored_case_count": len(approved_cases),
            "pending_excluded_count": pending_count,
            "metrics": metrics,
            "output_dir": str(output_dir),
        }
