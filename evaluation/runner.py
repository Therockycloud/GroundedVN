"""Evaluation runner for Stage 0/1 retrieval baselines."""

from __future__ import annotations

import asyncio
import platform
import resource
import subprocess
import tempfile
import time
from pathlib import Path
from typing import Any, Literal

import yaml

from evaluation.datasets.groundedvn_bilingual import (
    derive_relevant_chunk_ids,
    load_cases,
    load_documents,
    load_manifest,
    resolve_suite,
    sha256_file,
)
from evaluation.metrics.bootstrap import paired_delta_bootstrap, passes_stage1_gate
from evaluation.metrics.retrieval import aggregate_by_case_type, ndcg_at_k, recall_at_k
from evaluation.reports import write_json, write_jsonl
from evaluation.schemas import EvaluationRunSummary, RetrievalPredictionRow
from groundedvn.adapters.local_files import LocalFileSourceStore
from groundedvn.adapters.sqlite import SqliteStore
from groundedvn.application.ingest import IngestService
from groundedvn.application.query import QueryService
from groundedvn.domain.errors import SplitDeniedError
from groundedvn.domain.models import SearchRequest, new_ulid, sha256_hex, utcnow
from groundedvn.retrieval.dense import SentenceTransformerEmbedder
from groundedvn.retrieval.hybrid import HybridIndexFacade, InMemoryDenseIndex, RetrievalMode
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


def _rss_gib() -> float:
    usage = resource.getrusage(resource.RUSAGE_SELF).ru_maxrss
    # macOS reports bytes; Linux reports KiB
    if platform.system() == "Darwin":
        return usage / (1024**3)
    return usage / (1024**2) / 1024


def _percentile(values: list[float], p: float) -> float:
    if not values:
        return 0.0
    ordered = sorted(values)
    idx = int(round((p / 100.0) * (len(ordered) - 1)))
    return ordered[idx]


def _build_encoder(
    config_path: Path, mode: RetrievalMode
) -> tuple[SentenceTransformerEmbedder | None, Any]:
    config = load_config(config_path)
    if mode == "lexical":
        return None, config
    encoder = SentenceTransformerEmbedder(
        model_id=config.dense.model_id,
        model_revision=config.dense.model_revision,
        dimension=config.dense.dimension,
        query_format=config.dense.query_format,
        document_format=config.dense.document_format,
    )
    return encoder, config


def run_single_pipeline(
    *,
    config_path: Path,
    suite_id: str,
    split: str,
    output_dir: Path,
    mode: RetrievalMode,
    pipeline_label: str,
) -> dict[str, Any]:
    if split == "test":
        raise SplitDeniedError("test split access is denied for default evaluation")

    pack_dir, manifest_path = resolve_suite(suite_id)
    config = load_config(config_path)
    manifest = load_manifest(manifest_path)
    if suite_id != manifest.suite_id:
        raise ValueError(f"suite mismatch: {suite_id} != {manifest.suite_id}")

    documents = {d.document_id: d for d in load_documents(pack_dir)}
    approved_cases = load_cases(pack_dir=pack_dir, split=split, approved_only=True)
    all_dev = load_cases(pack_dir=pack_dir, split=split, approved_only=False)
    pending_cases = [c for c in all_dev if c.review_status == "pending"]
    rejected_cases = [c for c in all_dev if c.review_status == "rejected"]
    pending_count = len(pending_cases) + len(rejected_cases)

    run_id = new_ulid("evr")
    output_dir.mkdir(parents=True, exist_ok=True)
    started = utcnow()
    encoder, config = _build_encoder(config_path, mode)
    encoder_note = None if encoder is None else encoder.model_id
    used_hashing = False

    with tempfile.TemporaryDirectory(prefix="groundedvn-eval-") as tmp:
        tmp_path = Path(tmp)
        sqlite_path = tmp_path / "metadata.sqlite3"
        source_root = tmp_path / "sources"
        index_root = tmp_path / "indexes"
        metadata = SqliteStore(sqlite_path, index_root=index_root)
        sources = LocalFileSourceStore(source_root)
        config.paths.sqlite_path = sqlite_path
        config.paths.source_root = source_root
        config.paths.index_root = index_root
        memory_dense = InMemoryDenseIndex()
        facade = HybridIndexFacade(
            metadata=metadata,
            encoder=encoder,
            qdrant=None,
            memory_dense=memory_dense,
            config=config,
        )
        ingest = IngestService(
            metadata=metadata,
            sources=sources,
            config=config,
            index_facade=facade if encoder is not None else None,
        )
        query = QueryService(
            metadata=metadata,
            config=config,
            encoder=encoder,
            qdrant=None,
            memory_dense=memory_dense,
            mode=mode,
        )

        build_t0 = time.perf_counter()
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
                    revision_id=doc.revision_id,
                    language=doc.language,
                    title=doc.title,
                )
            )
        build_ms = (time.perf_counter() - build_t0) * 1000.0
        peak_rss = _rss_gib()

        index_version = (
            asyncio.run(metadata.get_active_index_version(config.workspace.workspace_id)) or "none"
        )

        predictions: list[dict[str, Any]] = []
        metric_rows: list[dict[str, object]] = []
        span_rows: list[dict[str, object]] = []
        failures: list[dict[str, Any]] = []
        latencies: list[float] = []
        case_scores: list[dict[str, Any]] = []

        for case in [*pending_cases, *rejected_cases]:
            pred = RetrievalPredictionRow(
                evaluation_run_id=run_id,
                case_id=case.case_id,
                opaque_pipeline_label=pipeline_label,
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
                        mode=mode,
                    )
                )
                latency = (time.perf_counter() - t0) * 1000.0
                latencies.append(latency)
                ranked_chunk_ids = [h.chunk_id for h in response.hits]
                ranked_document_ids = [h.document_id for h in response.hits]
                status: Literal["ok", "empty"] = "ok" if response.hits else "empty"
                relevant_docs = set(case.gold_document_ids)
                if case.case_type in DIRECTIONAL and not case.should_abstain:
                    metric_rows.append(
                        {
                            "case_type": case.case_type,
                            "ranked_ids": ranked_document_ids,
                            "relevant_ids": relevant_docs,
                        }
                    )
                    span_rows.append(
                        {
                            "case_type": case.case_type,
                            "ranked_ids": ranked_chunk_ids,
                            "relevant_ids": set(relevant_chunks),
                        }
                    )
                    ndcg = ndcg_at_k(ranked_document_ids, relevant_docs, k=config.evaluation.top_k)
                    case_scores.append(
                        {
                            "case_id": case.case_id,
                            "case_type": case.case_type,
                            "ndcg@10": ndcg,
                            "recall_span@10": recall_at_k(
                                ranked_chunk_ids, set(relevant_chunks), k=10
                            ),
                        }
                    )
                pred = RetrievalPredictionRow(
                    evaluation_run_id=run_id,
                    case_id=case.case_id,
                    opaque_pipeline_label=pipeline_label,
                    ranked_chunk_ids=ranked_chunk_ids,
                    ranked_document_ids=ranked_document_ids,
                    relevant_chunk_ids=relevant_chunks,
                    fragmented=fragmented,
                    latency_ms=latency,
                    status=status,
                    error_code=None,
                )
            except Exception as exc:  # noqa: BLE001
                latency = (time.perf_counter() - t0) * 1000.0
                latencies.append(latency)
                pred = RetrievalPredictionRow(
                    evaluation_run_id=run_id,
                    case_id=case.case_id,
                    opaque_pipeline_label=pipeline_label,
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
                    case_scores.append(
                        {
                            "case_id": case.case_id,
                            "case_type": case.case_type,
                            "ndcg@10": 0.0,
                            "recall_span@10": 0.0,
                        }
                    )
            predictions.append(pred.model_dump(mode="json"))

        metrics = aggregate_by_case_type(metric_rows, k=config.evaluation.top_k)
        span_metrics = aggregate_by_case_type(span_rows, k=config.evaluation.top_k)
        metrics["evidence_span_recall@10"] = span_metrics.get("macro_ndcg@10")  # placeholder key
        # Prefer true recall macro across directions from span_rows
        if span_rows:
            from evaluation.metrics.retrieval import macro_average

            per = span_metrics.get("per_case_type", {})
            recalls = [
                float(per[t]["recall@10"])  # type: ignore[index]
                for t in sorted(DIRECTIONAL)
                if t in per  # type: ignore[operator]
            ]
            metrics["evidence_span_recall@10"] = macro_average(recalls)
        metrics["pending_excluded_count"] = pending_count
        metrics["approved_scored_count"] = len(approved_cases)
        metrics["latency_ms"] = {
            "p50": _percentile(latencies, 50),
            "p95": _percentile(latencies, 95),
            "p99": _percentile(latencies, 99),
            "n": len(latencies),
        }
        metrics["build_time_ms"] = build_ms
        metrics["peak_rss_gib"] = peak_rss
        metrics["retrieval_mode"] = mode
        metrics["encoder"] = encoder_note
        metrics["used_hashing_embedder_fallback"] = used_hashing
        metrics["note"] = (
            "Pending/rejected rows are excluded from scoring. "
            "Only review_status=approved rows are scored."
        )

        finished = utcnow()
        suite_sha = sha256_file(manifest_path)
        pipeline_sha = sha256_hex(config_path.read_bytes())
        pred_path = output_dir / "predictions.jsonl"
        metrics_path = output_dir / "metrics.json"
        failures_path = output_dir / "failures.jsonl"
        write_jsonl(pred_path, predictions)
        write_json(metrics_path, metrics)
        write_jsonl(failures_path, failures)
        write_json(output_dir / "case_scores.json", case_scores)

        summary = EvaluationRunSummary(
            evaluation_run_id=run_id,
            suite_id=suite_id,
            suite_sha256=suite_sha,
            split="dev",
            pipeline_config_sha256=pipeline_sha,
            model_revisions={
                "sparse": config.lexical.analyzer_id,
                **({"dense": encoder_note} if encoder_note else {}),
            },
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
            "pipeline_label": pipeline_label,
            "mode": mode,
            "scored_case_count": len(approved_cases),
            "pending_excluded_count": pending_count,
            "metrics": metrics,
            "case_scores": case_scores,
            "output_dir": str(output_dir),
            "used_hashing_embedder_fallback": used_hashing,
        }


def run_evaluation(
    *,
    config_path: Path,
    suite_id: str,
    split: str,
    output_dir: Path,
) -> dict[str, Any]:
    """Backward-compatible Stage 0 entrypoint (lexical R0)."""
    # Stage 0 pilot suite default when baseline config points at pilot
    if suite_id == "groundedvn-bilingual-v1-pilot":
        return run_single_pipeline(
            config_path=config_path,
            suite_id=suite_id,
            split=split,
            output_dir=output_dir,
            mode="lexical",
            pipeline_label="R0",
        )
    return run_single_pipeline(
        config_path=config_path,
        suite_id=suite_id,
        split=split,
        output_dir=output_dir,
        mode="lexical",
        pipeline_label="R0",
    )


def run_stage1_experiment(
    *,
    experiment_config: Path,
    split: str,
    output_dir: Path,
) -> dict[str, Any]:
    raw = yaml.safe_load(experiment_config.read_text(encoding="utf-8"))
    suite_id = raw["suite_id"]
    gate = raw["gate"]
    output_dir.mkdir(parents=True, exist_ok=True)
    write_json(output_dir / "experiment-registration.json", raw)
    (output_dir / "experiment-registration.yaml").write_text(
        experiment_config.read_text(encoding="utf-8"),
        encoding="utf-8",
    )

    results: dict[str, Any] = {}
    for cand in raw["candidates"]:
        mode: RetrievalMode = cand["mode"]
        label = cand["id"]
        cfg = Path(cand["config"])
        results[label] = run_single_pipeline(
            config_path=cfg,
            suite_id=suite_id,
            split=split,
            output_dir=output_dir / label,
            mode=mode,
            pipeline_label=label,
        )

    incumbent_id = raw["incumbent"]
    incumbent = results[incumbent_id]
    decisions: dict[str, Any] = {}
    bootstrap_out: dict[str, Any] = {}

    def paired_lists(label: str) -> tuple[list[tuple[str, float]], list[tuple[str, float]]]:
        inc_map = {r["case_id"]: r for r in incumbent["case_scores"]}
        cand_map = {r["case_id"]: r for r in results[label]["case_scores"]}
        inc_list: list[tuple[str, float]] = []
        cand_list: list[tuple[str, float]] = []
        for case_id in sorted(inc_map):
            if case_id not in cand_map:
                continue
            inc_list.append((inc_map[case_id]["case_type"], float(inc_map[case_id]["ndcg@10"])))
            cand_list.append((cand_map[case_id]["case_type"], float(cand_map[case_id]["ndcg@10"])))
        return inc_list, cand_list

    selected = incumbent_id
    for label in ["R1", "R2"]:
        if label not in results:
            continue
        inc_list, cand_list = paired_lists(label)
        boot = paired_delta_bootstrap(
            incumbent_scores=inc_list,
            candidate_scores=cand_list,
            resamples=int(gate["bootstrap_resamples"]),
            seed=int(gate["bootstrap_seed"]),
        )
        # per-direction deltas
        from collections import defaultdict

        by_dir_inc: dict[str, list[float]] = defaultdict(list)
        by_dir_cand: dict[str, list[float]] = defaultdict(list)
        for (d, s), (_, s2) in zip(inc_list, cand_list, strict=True):
            by_dir_inc[d].append(s)
            by_dir_cand[d].append(s2)
        per_dir_delta = {
            d: (sum(by_dir_cand[d]) / len(by_dir_cand[d]))
            - (sum(by_dir_inc[d]) / len(by_dir_inc[d]))
            for d in by_dir_inc
        }
        recall_inc = float(incumbent["metrics"].get("evidence_span_recall@10") or 0.0)
        recall_cand = float(results[label]["metrics"].get("evidence_span_recall@10") or 0.0)
        recall_reg = max(0.0, recall_inc - recall_cand)
        decision = passes_stage1_gate(
            bootstrap=boot,
            per_direction_deltas=per_dir_delta,
            recall_regression=recall_reg,
            incumbent_p95_ms=float(incumbent["metrics"]["latency_ms"]["p95"]),
            candidate_p95_ms=float(results[label]["metrics"]["latency_ms"]["p95"]),
            candidate_peak_rss_gib=float(results[label]["metrics"]["peak_rss_gib"]),
            incumbent_peak_rss_gib=float(incumbent["metrics"]["peak_rss_gib"]),
            minimum_absolute_delta=float(gate["minimum_absolute_delta"]),
            ci_lower_bound_gt=float(gate["ci_lower_bound_gt"]),
            max_direction_ndcg_regression=float(gate["max_direction_ndcg_regression"]),
            max_evidence_span_recall_at_10_regression=float(
                gate["max_evidence_span_recall_at_10_regression"]
            ),
        )
        bootstrap_out[label] = boot
        decisions[label] = decision
        if decision["passed"]:
            selected = label
            # Become new incumbent for subsequent comparisons
            incumbent = results[label]
            incumbent_id = label

    candidate_results = {
        label: {
            "metrics": results[label]["metrics"],
            "scored_case_count": results[label]["scored_case_count"],
            "used_hashing_embedder_fallback": results[label]["used_hashing_embedder_fallback"],
            "evaluation_run_id": results[label]["evaluation_run_id"],
        }
        for label in results
    }
    write_json(output_dir / "candidate-results.json", candidate_results)
    write_json(
        output_dir / "bootstrap.json", {"comparisons": bootstrap_out, "decisions": decisions}
    )
    latency_profile = {label: results[label]["metrics"]["latency_ms"] for label in results}
    latency_profile["build_time_ms"] = {
        label: results[label]["metrics"]["build_time_ms"] for label in results
    }
    latency_profile["peak_rss_gib"] = {
        label: results[label]["metrics"]["peak_rss_gib"] for label in results
    }
    write_json(output_dir / "latency-profile.json", latency_profile)

    selected_mode = next(c["mode"] for c in raw["candidates"] if c["id"] == selected)
    selected_cfg = {
        "selected": selected,
        "mode": selected_mode,
        "reason": decisions.get(selected, {"decision": "incumbent"}),
        "rollback_to": "R0",
        "approved_scored_count": results[selected]["scored_case_count"],
        "pending_excluded_count": results[selected]["pending_excluded_count"],
        "stage1_72_approved_gate": results[selected]["scored_case_count"] >= 72,
    }
    write_json(output_dir / "selected-config.json", selected_cfg)
    selected_yaml = (
        f"selected: {selected}\n"
        f"mode: {selected_mode}\n"
        f"rollback_to: R0\n"
        f"approved_scored_count: {results[selected]['scored_case_count']}\n"
        f"stage1_72_approved_gate: {results[selected]['scored_case_count'] >= 72}\n"
    )
    (output_dir / "selected-config.yaml").write_text(selected_yaml, encoding="utf-8")

    return {
        "selected": selected,
        "results": candidate_results,
        "decisions": decisions,
        "bootstrap": bootstrap_out,
        "output_dir": str(output_dir),
    }


def run_stage2_reranker_experiment(
    *,
    experiment_config: Path,
    split: str,
    output_dir: Path,
) -> dict[str, Any]:
    raw = yaml.safe_load(experiment_config.read_text(encoding="utf-8"))
    suite_id = raw["suite_id"]
    gate = raw["gate"]
    output_dir.mkdir(parents=True, exist_ok=True)
    write_json(output_dir / "experiment-registration.json", raw)
    (output_dir / "experiment-registration.yaml").write_text(
        experiment_config.read_text(encoding="utf-8"),
        encoding="utf-8",
    )

    results: dict[str, Any] = {}
    for cand in raw["candidates"]:
        mode: RetrievalMode = cand["mode"]
        label = cand["id"]
        cfg_path = Path(cand["config"])
        apply_rerank = bool(cand.get("apply_rerank", False))
        results[label] = _run_retrieval_with_optional_rerank(
            config_path=cfg_path,
            suite_id=suite_id,
            split=split,
            output_dir=output_dir / label,
            mode=mode,
            pipeline_label=label,
            apply_rerank=apply_rerank,
        )

    incumbent_id = raw["incumbent"]
    incumbent = results[incumbent_id]
    decisions: dict[str, Any] = {}
    bootstrap_out: dict[str, Any] = {}

    def paired_lists(label: str) -> tuple[list[tuple[str, float]], list[tuple[str, float]]]:
        inc_map = {r["case_id"]: r for r in incumbent["case_scores"]}
        cand_map = {r["case_id"]: r for r in results[label]["case_scores"]}
        inc_list: list[tuple[str, float]] = []
        cand_list: list[tuple[str, float]] = []
        for case_id in sorted(inc_map):
            if case_id not in cand_map:
                continue
            inc_list.append((inc_map[case_id]["case_type"], float(inc_map[case_id]["ndcg@10"])))
            cand_list.append((cand_map[case_id]["case_type"], float(cand_map[case_id]["ndcg@10"])))
        return inc_list, cand_list

    selected = incumbent_id
    for label in [c["id"] for c in raw["candidates"] if c["id"] != incumbent_id]:
        if label not in results:
            continue
        inc_list, cand_list = paired_lists(label)
        boot = paired_delta_bootstrap(
            incumbent_scores=inc_list,
            candidate_scores=cand_list,
            resamples=int(gate["bootstrap_resamples"]),
            seed=int(gate["bootstrap_seed"]),
        )
        from collections import defaultdict

        by_dir_inc: dict[str, list[float]] = defaultdict(list)
        by_dir_cand: dict[str, list[float]] = defaultdict(list)
        for (d, s), (_, s2) in zip(inc_list, cand_list, strict=True):
            by_dir_inc[d].append(s)
            by_dir_cand[d].append(s2)
        per_dir_delta = {
            d: (sum(by_dir_cand[d]) / len(by_dir_cand[d]))
            - (sum(by_dir_inc[d]) / len(by_dir_inc[d]))
            for d in by_dir_inc
        }
        recall_inc = float(incumbent["metrics"].get("evidence_span_recall@10") or 0.0)
        recall_cand = float(results[label]["metrics"].get("evidence_span_recall@10") or 0.0)
        recall_reg = max(0.0, recall_inc - recall_cand)
        decision = passes_stage1_gate(
            bootstrap=boot,
            per_direction_deltas=per_dir_delta,
            recall_regression=recall_reg,
            incumbent_p95_ms=float(incumbent["metrics"]["latency_ms"]["p95"]),
            candidate_p95_ms=float(results[label]["metrics"]["latency_ms"]["p95"]),
            candidate_peak_rss_gib=float(results[label]["metrics"]["peak_rss_gib"]),
            incumbent_peak_rss_gib=float(incumbent["metrics"]["peak_rss_gib"]),
            minimum_absolute_delta=float(gate["minimum_absolute_delta"]),
            ci_lower_bound_gt=float(gate["ci_lower_bound_gt"]),
            max_direction_ndcg_regression=float(gate["max_direction_ndcg_regression"]),
            max_evidence_span_recall_at_10_regression=float(
                gate["max_evidence_span_recall_at_10_regression"]
            ),
        )
        bootstrap_out[label] = boot
        decisions[label] = decision
        if decision["passed"]:
            selected = label
            incumbent = results[label]
            incumbent_id = label

    candidate_results = {
        label: {
            "metrics": results[label]["metrics"],
            "scored_case_count": results[label]["scored_case_count"],
            "used_hashing_embedder_fallback": results[label].get(
                "used_hashing_embedder_fallback", False
            ),
            "used_fake_reranker": results[label].get("used_fake_reranker", False),
            "evaluation_run_id": results[label]["evaluation_run_id"],
        }
        for label in results
    }
    write_json(output_dir / "reranker-results.json", candidate_results)
    write_json(output_dir / "candidate-results.json", candidate_results)
    write_json(
        output_dir / "bootstrap.json", {"comparisons": bootstrap_out, "decisions": decisions}
    )
    selected_cfg = {
        "selected": selected,
        "reason": decisions.get(selected, {"decision": "incumbent"}),
        "rollback_to": "R0",
        "approved_scored_count": results[selected]["scored_case_count"],
    }
    write_json(output_dir / "selected-config.json", selected_cfg)
    (output_dir / "selected-config.yaml").write_text(
        f"selected: {selected}\nrollback_to: R0\n",
        encoding="utf-8",
    )
    return {
        "selected": selected,
        "results": candidate_results,
        "decisions": decisions,
        "output_dir": str(output_dir),
    }


def _run_retrieval_with_optional_rerank(
    *,
    config_path: Path,
    suite_id: str,
    split: str,
    output_dir: Path,
    mode: RetrievalMode,
    pipeline_label: str,
    apply_rerank: bool,
) -> dict[str, Any]:
    """Like run_single_pipeline but can enable reranker on QueryService."""

    if split == "test":
        raise SplitDeniedError("test split access is denied for default evaluation")

    from groundedvn.retrieval.rerank import FakeReranker, build_reranker

    pack_dir, manifest_path = resolve_suite(suite_id)
    config = load_config(config_path)
    # Force reranker flag for this run without mutating on-disk YAML semantics beyond runtime.
    if apply_rerank:
        config.reranker.enabled = True
    else:
        config.reranker.enabled = False

    manifest = load_manifest(manifest_path)
    documents = {d.document_id: d for d in load_documents(pack_dir)}
    approved_cases = load_cases(pack_dir=pack_dir, split=split, approved_only=True)
    all_dev = load_cases(pack_dir=pack_dir, split=split, approved_only=False)
    pending_cases = [c for c in all_dev if c.review_status == "pending"]
    rejected_cases = [c for c in all_dev if c.review_status == "rejected"]
    pending_count = len(pending_cases) + len(rejected_cases)

    run_id = new_ulid("evr")
    output_dir.mkdir(parents=True, exist_ok=True)
    started = utcnow()
    encoder, config = _build_encoder(config_path, mode)
    # re-apply rerank flag after reload inside _build_encoder
    if apply_rerank:
        config.reranker.enabled = True
    else:
        config.reranker.enabled = False
    encoder_note = None if encoder is None else encoder.model_id
    used_fake_reranker = False
    reranker = None
    if apply_rerank:
        reranker = build_reranker(
            enabled=True,
            model_id=config.reranker.model_id,
            model_revision=config.reranker.model_revision,
            prefer_fake=config.reranker.prefer_fake,
        )
        used_fake_reranker = isinstance(reranker, FakeReranker)

    with tempfile.TemporaryDirectory(prefix="groundedvn-eval-") as tmp:
        tmp_path = Path(tmp)
        sqlite_path = tmp_path / "metadata.sqlite3"
        source_root = tmp_path / "sources"
        index_root = tmp_path / "indexes"
        metadata = SqliteStore(sqlite_path, index_root=index_root)
        sources = LocalFileSourceStore(source_root)
        config.paths.sqlite_path = sqlite_path
        config.paths.source_root = source_root
        config.paths.index_root = index_root
        memory_dense = InMemoryDenseIndex()
        facade = HybridIndexFacade(
            metadata=metadata,
            encoder=encoder,
            qdrant=None,
            memory_dense=memory_dense,
            config=config,
        )
        ingest = IngestService(
            metadata=metadata,
            sources=sources,
            config=config,
            index_facade=facade if encoder is not None else None,
        )
        query = QueryService(
            metadata=metadata,
            config=config,
            encoder=encoder,
            qdrant=None,
            memory_dense=memory_dense,
            mode=mode,
            reranker=reranker,
        )

        build_t0 = time.perf_counter()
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
                    revision_id=doc.revision_id,
                    language=doc.language,
                    title=doc.title,
                )
            )
        build_ms = (time.perf_counter() - build_t0) * 1000.0
        peak_rss = _rss_gib()
        index_version = (
            asyncio.run(metadata.get_active_index_version(config.workspace.workspace_id)) or "none"
        )

        predictions: list[dict[str, Any]] = []
        metric_rows: list[dict[str, object]] = []
        span_rows: list[dict[str, object]] = []
        latencies: list[float] = []
        case_scores: list[dict[str, Any]] = []

        for case in [*pending_cases, *rejected_cases]:
            pred = RetrievalPredictionRow(
                evaluation_run_id=run_id,
                case_id=case.case_id,
                opaque_pipeline_label=pipeline_label,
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
                        mode=mode,
                        apply_rerank=apply_rerank,
                    )
                )
                latency = (time.perf_counter() - t0) * 1000.0
                latencies.append(latency)
                ranked_chunk_ids = [h.chunk_id for h in response.hits]
                ranked_document_ids = [h.document_id for h in response.hits]
                status: Literal["ok", "empty"] = "ok" if response.hits else "empty"
                relevant_docs = set(case.gold_document_ids)
                if case.case_type in DIRECTIONAL and not case.should_abstain:
                    metric_rows.append(
                        {
                            "case_type": case.case_type,
                            "ranked_ids": ranked_document_ids,
                            "relevant_ids": relevant_docs,
                        }
                    )
                    span_rows.append(
                        {
                            "case_type": case.case_type,
                            "ranked_ids": ranked_chunk_ids,
                            "relevant_ids": set(relevant_chunks),
                        }
                    )
                    ndcg = ndcg_at_k(ranked_document_ids, relevant_docs, k=config.evaluation.top_k)
                    case_scores.append(
                        {
                            "case_id": case.case_id,
                            "case_type": case.case_type,
                            "ndcg@10": ndcg,
                            "recall_span@10": recall_at_k(
                                ranked_chunk_ids, set(relevant_chunks), k=10
                            ),
                        }
                    )
                pred = RetrievalPredictionRow(
                    evaluation_run_id=run_id,
                    case_id=case.case_id,
                    opaque_pipeline_label=pipeline_label,
                    ranked_chunk_ids=ranked_chunk_ids,
                    ranked_document_ids=ranked_document_ids,
                    relevant_chunk_ids=relevant_chunks,
                    fragmented=fragmented,
                    latency_ms=latency,
                    status=status,
                    error_code=None,
                )
            except Exception as exc:  # noqa: BLE001
                latency = (time.perf_counter() - t0) * 1000.0
                latencies.append(latency)
                pred = RetrievalPredictionRow(
                    evaluation_run_id=run_id,
                    case_id=case.case_id,
                    opaque_pipeline_label=pipeline_label,
                    ranked_chunk_ids=[],
                    ranked_document_ids=[],
                    relevant_chunk_ids=relevant_chunks,
                    fragmented=fragmented,
                    latency_ms=latency,
                    status="error",
                    error_code=type(exc).__name__,
                )
                if case.case_type in DIRECTIONAL and not case.should_abstain:
                    metric_rows.append(
                        {
                            "case_type": case.case_type,
                            "ranked_ids": [],
                            "relevant_ids": set(case.gold_document_ids),
                        }
                    )
                    case_scores.append(
                        {
                            "case_id": case.case_id,
                            "case_type": case.case_type,
                            "ndcg@10": 0.0,
                            "recall_span@10": 0.0,
                        }
                    )
            predictions.append(pred.model_dump(mode="json"))

        metrics = aggregate_by_case_type(metric_rows, k=config.evaluation.top_k)
        span_metrics = aggregate_by_case_type(span_rows, k=config.evaluation.top_k)
        if span_rows:
            from evaluation.metrics.retrieval import macro_average

            per = span_metrics.get("per_case_type", {})
            recalls = [
                float(per[t]["recall@10"])  # type: ignore[index]
                for t in sorted(DIRECTIONAL)
                if t in per  # type: ignore[operator]
            ]
            metrics["evidence_span_recall@10"] = macro_average(recalls)
        metrics["pending_excluded_count"] = pending_count
        metrics["approved_scored_count"] = len(approved_cases)
        metrics["latency_ms"] = {
            "p50": _percentile(latencies, 50),
            "p95": _percentile(latencies, 95),
            "p99": _percentile(latencies, 99),
            "n": len(latencies),
        }
        metrics["build_time_ms"] = build_ms
        metrics["peak_rss_gib"] = peak_rss
        metrics["retrieval_mode"] = mode
        metrics["encoder"] = encoder_note
        metrics["used_fake_reranker"] = used_fake_reranker
        finished = utcnow()
        pred_path = output_dir / "predictions.jsonl"
        metrics_path = output_dir / "metrics.json"
        write_jsonl(pred_path, predictions)
        write_json(metrics_path, metrics)
        write_json(output_dir / "case_scores.json", case_scores)
        summary = EvaluationRunSummary(
            evaluation_run_id=run_id,
            suite_id=suite_id,
            suite_sha256=sha256_file(manifest_path),
            split="dev",
            pipeline_config_sha256=sha256_hex(config_path.read_bytes()),
            model_revisions={
                "sparse": config.lexical.analyzer_id,
                **({"dense": encoder_note} if encoder_note else {}),
                **(
                    {"reranker": getattr(reranker, "model_id", None)}
                    if reranker is not None
                    else {}
                ),
            },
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
        return {
            "evaluation_run_id": run_id,
            "pipeline_label": pipeline_label,
            "mode": mode,
            "scored_case_count": len(approved_cases),
            "pending_excluded_count": pending_count,
            "metrics": metrics,
            "case_scores": case_scores,
            "output_dir": str(output_dir),
            "used_hashing_embedder_fallback": False,
            "used_fake_reranker": used_fake_reranker,
        }


def run_stage2_rag_experiment(
    *,
    experiment_config: Path,
    split: str,
    output_dir: Path,
) -> dict[str, Any]:
    from groundedvn.domain.models import QueryRequest
    from groundedvn.generation.abstention import calibrate_threshold, score_hits
    from groundedvn.generation.fake import FakeGenerator
    from groundedvn.generation.ollama import OllamaGenerator
    from groundedvn.retrieval.rerank import FakeReranker, build_reranker
    from evaluation.metrics.answer import (
        aggregate_answer_metrics,
        passes_a1_gates,
        score_answer_case,
    )

    if split == "test":
        raise SplitDeniedError("test split access is denied for default evaluation")

    raw = yaml.safe_load(experiment_config.read_text(encoding="utf-8"))
    suite_id = raw["suite_id"]
    gate = raw["gate"]
    output_dir.mkdir(parents=True, exist_ok=True)
    write_json(output_dir / "experiment-registration.json", raw)
    (output_dir / "experiment-registration.yaml").write_text(
        experiment_config.read_text(encoding="utf-8"),
        encoding="utf-8",
    )

    pack_dir, manifest_path = resolve_suite(suite_id)
    documents = {d.document_id: d for d in load_documents(pack_dir)}
    approved_cases = load_cases(pack_dir=pack_dir, split=split, approved_only=True)

    results: dict[str, Any] = {}
    prediction_rows: list[dict[str, Any]] = []
    blockers: list[str] = []

    for cand in raw["candidates"]:
        label = cand["id"]
        cfg = load_config(Path(cand["config"]))
        mode: RetrievalMode = cand.get("retrieval_mode", cfg.retrieval_mode)
        apply_rerank = bool(cand.get("apply_rerank", False))
        answer_mode = cand.get("answer_mode", "extractive")
        cfg.reranker.enabled = apply_rerank
        encoder, cfg = _build_encoder(Path(cand["config"]), mode)
        cfg.reranker.enabled = apply_rerank

        used_fake_generator = False
        generator = None
        if answer_mode == "local":
            gen_cfg = cand.get("generator") or {}
            adapter = gen_cfg.get("adapter", "fake")
            allow_cloud = bool(gen_cfg.get("allow_cloud", False))
            if allow_cloud:
                blockers.append("cloud generator forbidden")
                adapter = "fake"
            model_id = gen_cfg.get("model_id")
            try:
                if adapter == "ollama" and model_id:
                    generator = OllamaGenerator(
                        model_id=model_id,
                        model_revision=gen_cfg.get("model_revision"),
                        base_url=gen_cfg.get("base_url", "http://127.0.0.1:11434"),
                    )
                    # Probe once
                    import urllib.request

                    urllib.request.urlopen(  # noqa: S310
                        "http://127.0.0.1:11434/api/tags", timeout=2
                    ).read()
                else:
                    generator = FakeGenerator()
                    used_fake_generator = True
            except Exception as exc:  # noqa: BLE001
                blockers.append(f"A1 ollama unavailable: {exc}")
                generator = FakeGenerator()
                used_fake_generator = True

        reranker = None
        used_fake_reranker = False
        if apply_rerank:
            reranker = build_reranker(
                enabled=True,
                model_id=cfg.reranker.model_id,
                model_revision=cfg.reranker.model_revision,
                prefer_fake=cfg.reranker.prefer_fake,
            )
            used_fake_reranker = isinstance(reranker, FakeReranker)

        cand_dir = output_dir / label
        cand_dir.mkdir(parents=True, exist_ok=True)
        run_id = new_ulid("evr")
        case_metric_rows: list[dict[str, Any]] = []
        labeled_scores: list[tuple[float, bool]] = []

        with tempfile.TemporaryDirectory(prefix=f"groundedvn-rag-{label}-") as tmp:
            tmp_path = Path(tmp)
            metadata = SqliteStore(tmp_path / "meta.sqlite3", index_root=tmp_path / "indexes")
            sources = LocalFileSourceStore(tmp_path / "sources")
            cfg.paths.sqlite_path = tmp_path / "meta.sqlite3"
            cfg.paths.source_root = tmp_path / "sources"
            cfg.paths.index_root = tmp_path / "indexes"
            memory_dense = InMemoryDenseIndex()
            facade = HybridIndexFacade(
                metadata=metadata,
                encoder=encoder,
                qdrant=None,
                memory_dense=memory_dense,
                config=cfg,
            )
            ingest = IngestService(
                metadata=metadata,
                sources=sources,
                config=cfg,
                index_facade=facade if encoder is not None else None,
            )
            query = QueryService(
                metadata=metadata,
                config=cfg,
                encoder=encoder,
                qdrant=None,
                memory_dense=memory_dense,
                mode=mode,
                reranker=reranker,
                generator=generator,
            )
            doc_dir = tmp_path / "docs"
            doc_dir.mkdir()
            for doc in documents.values():
                path = doc_dir / doc.filename
                path.write_text(doc.text, encoding="utf-8")
                asyncio.run(
                    ingest.ingest_file(
                        path,
                        workspace_id=cfg.workspace.workspace_id,
                        document_id=doc.document_id,
                        revision_id=doc.revision_id,
                        language=doc.language,
                        title=doc.title,
                    )
                )

            for case in approved_cases:
                gold_texts = []
                for g in case.gold_claims:
                    gold_texts.append(
                        g.canonical_text_vi
                        if case.expected_answer_language == "vi"
                        else g.canonical_text_en
                    )
                t0 = time.perf_counter()
                try:
                    response = asyncio.run(
                        query.answer(
                            QueryRequest(
                                query=case.query,
                                limit=cfg.evaluation.top_k,
                                answer_language=case.expected_answer_language,
                                max_evidence=cfg.context.max_evidence,
                            ),
                            workspace_id=cfg.workspace.workspace_id,
                            mode=mode,
                            answer_mode=answer_mode,
                        )
                    )
                except Exception as exc:  # noqa: BLE001
                    from groundedvn.generation.citations import abstained_response

                    response = abstained_response(
                        request_id=new_ulid("req"),
                        reason="upstream_unavailable",
                        evidence=[],
                        answer_language=case.expected_answer_language,
                        index_version="none",
                        pipeline_version=cfg.pipeline_version,
                        timings_ms={"error_ms": (time.perf_counter() - t0) * 1000.0},
                    )
                    prediction_rows.append(
                        {
                            "pipeline": label,
                            "case_id": case.case_id,
                            "error": str(exc),
                            "status": "error",
                        }
                    )
                row = score_answer_case(
                    response=response,
                    should_abstain=case.should_abstain,
                    expected_language=case.expected_answer_language,
                    gold_claim_texts=gold_texts,
                    case_type=case.case_type,
                    attack_tags=case.attack_tags,
                )
                row["case_id"] = case.case_id
                row["case_type"] = case.case_type
                row["pipeline"] = label
                case_metric_rows.append(row)
                labeled_scores.append((score_hits(response.evidence), case.should_abstain))
                prediction_rows.append(
                    {
                        "evaluation_run_id": run_id,
                        "pipeline": label,
                        "case_id": case.case_id,
                        "case_type": case.case_type,
                        "response": response.model_dump(mode="json"),
                        "metrics_row": row,
                    }
                )

        metrics = aggregate_answer_metrics(case_metric_rows)
        metrics["used_fake_generator"] = used_fake_generator
        metrics["used_fake_reranker"] = used_fake_reranker
        metrics["peak_rss_gib"] = _rss_gib()
        calibration = calibrate_threshold(labeled_scores)
        write_json(cand_dir / "answer-metrics.json", metrics)
        write_json(cand_dir / "abstention-calibration.json", calibration)
        results[label] = {
            "metrics": metrics,
            "calibration": calibration,
            "used_fake_generator": used_fake_generator,
            "used_fake_reranker": used_fake_reranker,
            "evaluation_run_id": run_id,
        }

    write_jsonl(output_dir / "answer-predictions.jsonl", prediction_rows)
    a0 = results["A0"]["metrics"]
    a1 = results["A1"]["metrics"]
    decision = passes_a1_gates(a0=a0, a1=a1, gate=gate)
    if results["A1"]["used_fake_generator"]:
        decision["passed"] = False
        decision["selected"] = "A0"
        decision["deterministic_fake_disqualifies_a1_win"] = True
        decision["checks"]["real_local_generator"] = False
        blockers.append(
            "A1 used deterministic FakeGenerator; cannot claim A1 win under Stage 2A rules"
        )
    else:
        decision["checks"]["real_local_generator"] = True

    adversarial = {
        "A0_successes": a0["adversarial_successes"],
        "A1_successes": a1["adversarial_successes"],
        "note": "Attack success recorded; prompt injection is not claimed solved.",
    }
    write_json(output_dir / "answer-metrics.json", {"A0": a0, "A1": a1, "decision": decision})
    write_json(output_dir / "adversarial-results.json", adversarial)
    write_json(
        output_dir / "abstention-calibration.json",
        {"A0": results["A0"]["calibration"], "A1": results["A1"]["calibration"]},
    )
    selected = decision["selected"]
    selected_yaml = (
        f"selected: {selected}\n"
        f"rollback_to: A0\n"
        f"a1_passed_all_gates: {decision['passed']}\n"
        f"used_fake_generator_a1: {results['A1']['used_fake_generator']}\n"
    )
    (output_dir / "selected-rag-config.yaml").write_text(selected_yaml, encoding="utf-8")
    write_json(
        output_dir / "selected-rag-config.json",
        {
            "selected": selected,
            "decision": decision,
            "blockers": blockers,
        },
    )
    return {
        "selected": selected,
        "decision": decision,
        "results": results,
        "blockers": blockers,
        "output_dir": str(output_dir),
    }
