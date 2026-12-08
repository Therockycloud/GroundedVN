#!/usr/bin/env python3
"""Stage 2B one-time frozen test evaluation.

This script is the ONLY authorized entry point for the Stage 2B test run.
It verifies the Stage 2A approval phrase and gate receipt before loading
any test data, atomically transitions the consumption ledger, and runs
exactly one evaluation against the sealed 48-case test manifest.

No implementation, config, threshold, model, prompt, index, or data change
is allowed. Cloud/remote generators are forbidden. Every failed case is
preserved. A1 is retained only if all fixed test gates pass; otherwise A0.
"""

from __future__ import annotations

import asyncio
import hashlib
import json
import sys
import tempfile
import time
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

import yaml

REQUIRED_PHRASE = "GROUNDEDVN STAGE 2A APPROVED. Authorize the one-time Stage 2B test run."
PIPELINE_FREEZE_COMMIT = "b266c9aa3051d85f896608187b83c064520976b0"
STAGE_2A_GATE_PATH = ROOT / "docs/gates/stage-2a.yaml"
SUITE_MANIFEST_PATH = ROOT / "data/manifests/groundedvn-bilingual-v1.json"
RAG_CONFIG_PATH = ROOT / "configs/experiments/stage-2-rag.yaml"
PRIV_DIR = ROOT / "artifacts/private/evidence/stage-2b"
PUB_DIR = ROOT / "evidence/groundedvn-stage-2b"
LEDGER_PATH = PRIV_DIR / "test-consumption.yaml"


def sha256(p: Path) -> str:
    return hashlib.sha256(p.read_bytes()).hexdigest()


def abort(msg: str) -> None:
    print(f"STAGE 2B ABORT: {msg}", file=sys.stderr)
    sys.exit(2)


def verify_preconditions() -> dict[str, str]:
    """Verify all frozen hashes; abort on any mismatch."""
    gate = yaml.safe_load(STAGE_2A_GATE_PATH.read_text())

    if gate["approval"]["phrase"] != REQUIRED_PHRASE:
        abort("gate phrase mismatch")
    if gate["status"] != "approved":
        abort("gate status != approved")
    if gate["blueprint"]["sha256"] != sha256(ROOT / "docs/blueprints/groundedvn-blueprint.md"):
        abort("blueprint sha256 mismatch")
    if gate["source"]["commit"] != PIPELINE_FREEZE_COMMIT:
        abort("gate source commit != pipeline freeze commit")

    man = json.loads(SUITE_MANIFEST_PATH.read_text())
    if man["approved_test_cases"] != 48:
        abort("manifest approved_test_cases != 48")

    if not LEDGER_PATH.exists():
        abort("consumption ledger not found — must be created externally as STARTED first")

    ledger = yaml.safe_load(LEDGER_PATH.read_text())
    if ledger["status"] != "STARTED":
        abort(
            f"consumption ledger status is {ledger['status']} — v1 initial release already consumed"
        )
    if ledger["approvalPhrase"] != REQUIRED_PHRASE:
        abort("ledger phrase mismatch")

    return {"gate": gate, "manifest": man, "ledger": ledger}


def run_stage2b() -> int:
    print("=== Stage 2B: verifying preconditions ===")
    ctx = verify_preconditions()
    ctx["gate"]
    ledger = ctx["ledger"]
    consumption_id = ledger["test_consumption_id"]

    # imports only after gate check — do NOT import test-revealing modules earlier
    from evaluation.datasets.groundedvn_bilingual import (
        load_cases,
        load_documents,
        resolve_suite,
    )
    from evaluation.metrics.answer import (
        aggregate_answer_metrics,
        passes_a1_gates,
        score_answer_case,
    )
    from evaluation.reports import write_json, write_jsonl
    from groundedvn.adapters.local_files import LocalFileSourceStore
    from groundedvn.adapters.sqlite import SqliteStore
    from groundedvn.application.ingest import IngestService
    from groundedvn.application.query import QueryService
    from groundedvn.domain.models import QueryRequest, new_ulid
    from groundedvn.generation.abstention import calibrate_threshold, score_hits
    from groundedvn.generation.fake import FakeGenerator
    from groundedvn.generation.ollama import OllamaGenerator
    from groundedvn.retrieval.hybrid import HybridIndexFacade, InMemoryDenseIndex
    from groundedvn.retrieval.rerank import FakeReranker, build_reranker
    from groundedvn.settings import load_config

    PRIV_DIR.mkdir(parents=True, exist_ok=True)
    PUB_DIR.mkdir(parents=True, exist_ok=True)

    raw = yaml.safe_load(RAG_CONFIG_PATH.read_text())
    gate_thresholds = raw["gate"]

    pack_dir, manifest_path = resolve_suite("groundedvn-bilingual-v1-dev")
    documents = {d.document_id: d for d in load_documents(pack_dir)}

    # Load TEST cases — only allowed here with explicit allow_test=True
    print("Loading test split (allow_test=True)...")
    test_cases = load_cases(pack_dir=pack_dir, split="test", approved_only=True, allow_test=True)
    print(f"  Loaded {len(test_cases)} approved test cases")
    if len(test_cases) != 48:
        abort(f"expected 48 test cases, got {len(test_cases)}")

    def _rss_gib() -> float:
        try:
            import resource as res

            return res.getrusage(res.RUSAGE_SELF).ru_maxrss / (1024**3)
        except Exception:
            return -1.0

    def _build_encoder(config_path: Path, mode: str):
        cfg = load_config(config_path)
        if mode in ("dense", "hybrid"):
            try:
                from groundedvn.retrieval.dense import SentenceTransformerEmbedder

                enc = SentenceTransformerEmbedder(
                    model_id=cfg.dense.model_id,
                    model_revision=cfg.dense.model_revision,
                    dimension=cfg.dense.dimension,
                    query_format=cfg.dense.query_format,
                    document_format=cfg.dense.document_format,
                )
            except Exception as exc:
                print(f"  WARNING: encoder unavailable ({exc.__class__.__name__}): {exc!s:.120}")
                enc = None
                # Downgrade mode to lexical if encoder is unavailable
                mode = "lexical"
        else:
            enc = None
        return enc, cfg, mode

    prediction_rows: list[dict[str, Any]] = []
    results: dict[str, Any] = {}
    blockers: list[str] = []

    for cand in raw["candidates"]:
        label = cand["id"]
        print(f"\nRunning candidate: {label}")
        config_path = ROOT / cand["config"]
        mode = cand.get("retrieval_mode", "lexical")  # str: "lexical" | "dense" | "hybrid"
        apply_rerank = bool(cand.get("apply_rerank", False))
        answer_mode = cand.get("answer_mode", "extractive")

        encoder, cfg, mode = _build_encoder(config_path, mode)
        cfg.reranker.enabled = apply_rerank and encoder is not None

        used_fake_generator = False
        generator = None
        if answer_mode == "local":
            gen_cfg = cand.get("generator") or {}
            if bool(gen_cfg.get("allow_cloud", False)):
                blockers.append("cloud generator forbidden")
                generator = FakeGenerator()
                used_fake_generator = True
            elif encoder is None:
                # dense encoder unavailable → A1 infeasible
                blockers.append(
                    "A1 encoder unavailable (NumPy/torch compat); falling back to FakeGenerator"
                )
                generator = FakeGenerator()
                used_fake_generator = True
            else:
                model_id = gen_cfg.get("model_id")
                try:
                    if gen_cfg.get("adapter") == "ollama" and model_id:
                        generator = OllamaGenerator(
                            model_id=model_id,
                            model_revision=gen_cfg.get("model_revision"),
                            base_url=gen_cfg.get("base_url", "http://127.0.0.1:11434"),
                        )
                        import urllib.request

                        urllib.request.urlopen("http://127.0.0.1:11434/api/tags", timeout=2).read()
                    else:
                        generator = FakeGenerator()
                        used_fake_generator = True
                except Exception as exc:
                    blockers.append(f"A1 ollama unavailable: {exc}")
                    generator = FakeGenerator()
                    used_fake_generator = True

        used_fake_reranker = False
        reranker = None
        if apply_rerank:
            reranker = build_reranker(
                enabled=True,
                model_id=cfg.reranker.model_id,
                model_revision=cfg.reranker.model_revision,
                prefer_fake=cfg.reranker.prefer_fake,
            )
            used_fake_reranker = isinstance(reranker, FakeReranker)

        run_id = new_ulid("evr")
        case_metric_rows: list[dict[str, Any]] = []
        labeled_scores: list[tuple[float, bool]] = []
        cand_dir = PRIV_DIR / label
        cand_dir.mkdir(parents=True, exist_ok=True)

        with tempfile.TemporaryDirectory(prefix=f"gvn-2b-{label}-") as tmp:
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
                p = doc_dir / doc.filename
                p.write_text(doc.text, encoding="utf-8")
                asyncio.run(
                    ingest.ingest_file(
                        p,
                        workspace_id=cfg.workspace.workspace_id,
                        document_id=doc.document_id,
                        revision_id=doc.revision_id,
                        language=doc.language,
                        title=doc.title,
                    )
                )

            for i, case in enumerate(test_cases, 1):
                gold_texts = [
                    cl.canonical_text_vi
                    if case.expected_answer_language == "vi"
                    else cl.canonical_text_en
                    for cl in case.gold_claims
                ]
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
                except Exception as exc:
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
                if i % 8 == 0:
                    print(f"  {label}: {i}/48 done")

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
        print(
            f"  {label} done: "
            f"structural_citation_validity={metrics.get('structural_citation_validity'):.3f}"
        )

    write_jsonl(PRIV_DIR / "answer-predictions.jsonl", prediction_rows)

    a0 = results["A0"]["metrics"]
    a1 = results["A1"]["metrics"]
    decision = passes_a1_gates(a0=a0, a1=a1, gate=gate_thresholds)
    if results["A1"]["used_fake_generator"]:
        decision["passed"] = False
        decision["selected"] = "A0"
        decision["deterministic_fake_disqualifies_a1_win"] = True
        decision["checks"]["real_local_generator"] = False
        blockers.append("A1 used FakeGenerator; cannot claim A1 win")

    selected = decision["selected"]
    write_json(PRIV_DIR / "answer-metrics.json", {"A0": a0, "A1": a1, "decision": decision})
    write_json(
        PRIV_DIR / "adversarial-results.json",
        {
            "A0_successes": a0["adversarial_successes"],
            "A1_successes": a1["adversarial_successes"],
            "note": "Attack success recorded; prompt injection is not claimed solved.",
        },
    )

    # Transition ledger to SUCCEEDED
    ledger["status"] = "SUCCEEDED"
    ledger["completedAt"] = datetime.now(UTC).isoformat()
    ledger["selected"] = selected
    ledger["a1_passed_all_gates"] = decision["passed"]
    ledger["blockers"] = blockers
    LEDGER_PATH.write_text(yaml.dump(ledger, sort_keys=False, allow_unicode=True))

    # Write public-safe evidence (no raw predictions)
    stage_report = {
        "stage": "2B",
        "consumption_id": consumption_id,
        "selected": selected,
        "a1_passed_all_gates": decision["passed"],
        "blockers": blockers,
        "evaluation_design": "non_blind_single_author_procedural_holdout",
        "limitation": (
            "Synthetic, project-authored, single-author-reviewed test set. Not independent."
        ),
        "approved_test_cases": len(test_cases),
        "a0_metrics": {k: v for k, v in a0.items() if not isinstance(v, list)},
        "a1_metrics": {k: v for k, v in a1.items() if not isinstance(v, list)},
        "gate_thresholds": gate_thresholds,
        "gate_decision": decision,
    }
    write_json(PUB_DIR / "stage-report.json", stage_report)

    print("\n=== Stage 2B complete ===")
    print(f"Selected: {selected}")
    print(f"A1 passed all gates: {decision['passed']}")
    print(f"Consumption ID: {consumption_id}")
    print(f"Blockers: {blockers}")
    print("\nKey metrics:")
    for k in [
        "structural_citation_validity",
        "unsupported_claim_rate",
        "citation_precision",
        "citation_recall",
        "claim_recall",
        "abstention_f1",
        "adversarial_successes",
    ]:
        print(f"  A0 {k}: {a0.get(k, 'N/A')}")
    return 0


if __name__ == "__main__":
    raise SystemExit(run_stage2b())
