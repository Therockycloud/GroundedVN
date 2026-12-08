"""Stage 4 async ingestion: API enqueue + real worker + poll."""

from __future__ import annotations

from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from groundedvn.api.app import build_state, create_app
from groundedvn.jobs.ingest_executor import build_ingest_executor
from groundedvn.jobs.worker import JobWorker
from groundedvn.settings import (
    ApiSettings,
    AuthSettings,
    BaselineConfig,
    JobsSettings,
    PathSettings,
)

WS = "wsp_01JGVN0BASE000000000000001"


@pytest.fixture()
def async_client(tmp_path: Path) -> tuple[TestClient, object]:
    config = BaselineConfig(
        paths=PathSettings(
            data_dir=tmp_path,
            sqlite_path=tmp_path / "meta.sqlite3",
            source_root=tmp_path / "sources",
            index_root=tmp_path / "indexes",
        ),
        api=ApiSettings(host="127.0.0.1", cors_origins=[], auth_required=False),
        auth=AuthSettings(required=False),
        jobs=JobsSettings(enabled=True, quarantine_dir=tmp_path / "quarantine"),
    )
    state = build_state(config=config)
    app = create_app(state=state)
    return TestClient(app), state


def test_async_ingest_enqueue_worker_poll_search(
    async_client: tuple[TestClient, object],
) -> None:
    client, state = async_client
    content = b"# Async\n\nYellow key lockout for nebula arm maintenance.\n"
    accepted = client.post(
        f"/v1/workspaces/{WS}/async-ingestions",
        files={"file": ("async.md", content, "text/markdown")},
        data={"language": "en", "title": "Async doc"},
        headers={"Idempotency-Key": "async-test-1"},
    )
    assert accepted.status_code == 202, accepted.text
    body = accepted.json()
    assert body["created"] is True
    job_id = body["job"]["job_id"]

    worker = JobWorker(
        state.job_store,
        worker_id="test-worker",
        executor=build_ingest_executor(state.ingest),
    )
    final = worker.process_one()
    assert final is not None
    assert final.state == "ACTIVE"

    poll = client.get(f"/v1/workspaces/{WS}/async-ingestions/{job_id}")
    assert poll.status_code == 200
    assert poll.json()["job"]["state"] == "ACTIVE"
    assert poll.json()["steps"]

    search = client.post(
        f"/v1/workspaces/{WS}/search",
        json={"query": "nebula arm yellow key", "limit": 5},
    )
    assert search.status_code == 200
    assert search.json()["hits"]


def test_async_ingest_idempotent_accept(async_client: tuple[TestClient, object]) -> None:
    client, _state = async_client
    content = b"Duplicate async ingest payload.\n"
    headers = {"Idempotency-Key": "async-dup-key"}
    first = client.post(
        f"/v1/workspaces/{WS}/async-ingestions",
        files={"file": ("dup.md", content, "text/markdown")},
        headers=headers,
    )
    second = client.post(
        f"/v1/workspaces/{WS}/async-ingestions",
        files={"file": ("dup.md", content, "text/markdown")},
        headers=headers,
    )
    assert first.status_code == 202
    assert second.status_code == 202
    assert first.json()["job"]["job_id"] == second.json()["job"]["job_id"]
    assert second.json()["created"] is False


def test_async_ingest_rejects_path_traversal(
    async_client: tuple[TestClient, object],
) -> None:
    client, _state = async_client
    resp = client.post(
        f"/v1/workspaces/{WS}/async-ingestions",
        files={"file": ("../../evil.md", b"# x\n", "text/markdown")},
        headers={"Idempotency-Key": "path-traversal"},
    )
    assert resp.status_code == 400


def test_async_ingest_disabled_returns_501(tmp_path: Path) -> None:
    config = BaselineConfig(
        paths=PathSettings(
            data_dir=tmp_path,
            sqlite_path=tmp_path / "meta.sqlite3",
            source_root=tmp_path / "sources",
            index_root=tmp_path / "indexes",
        ),
        api=ApiSettings(host="127.0.0.1", cors_origins=[], auth_required=False),
        auth=AuthSettings(required=False),
        jobs=JobsSettings(enabled=False),
    )
    state = build_state(config=config)
    client = TestClient(create_app(state=state))
    resp = client.post(
        f"/v1/workspaces/{WS}/async-ingestions",
        files={"file": ("x.md", b"# x\n", "text/markdown")},
    )
    assert resp.status_code == 501
