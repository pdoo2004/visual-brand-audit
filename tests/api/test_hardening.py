"""Hardening tests (SCRUM-163): restart recovery and app wiring."""

import warnings
from pathlib import Path

from fastapi.testclient import TestClient

from brandlens.api import db as database
from brandlens.api.app import create_app
from brandlens.api.config import Settings


def _seed_job(db_path: Path, job_id: str, status: str) -> list[str]:
    """One job in ``status`` with a finished image and an unfinished one."""
    with database.get_conn(db_path) as conn:
        database.create_job(conn, job_id=job_id, rubric_id="default-v1-draft")
        database.set_job_status(conn, job_id, status)
        done = database.create_image(conn, job_id=job_id, ordinal=0, source="upload:a.jpg")
        pending = database.create_image(conn, job_id=job_id, ordinal=1, source="upload:b.jpg")
        database.save_image_result(conn, done, status="scored", overall_score=80.0)
    return [done, pending]


def test_fail_interrupted_jobs_closes_running_jobs_only(tmp_path):
    db_path = tmp_path / "t.db"
    database.init_db(db_path)
    running = [f"00000000-0000-4000-8000-00000000000{i}" for i in range(1, 6)]
    for job_id, status in zip(
        running, ["queued", "crawling", "preprocessing", "analyzing", "scoring"], strict=True
    ):
        _seed_job(db_path, job_id, status)
    finished = "00000000-0000-4000-8000-000000000009"
    _seed_job(db_path, finished, "completed")

    with database.get_conn(db_path) as conn:
        failed = database.fail_interrupted_jobs(conn)
    assert sorted(failed) == sorted(running)

    with database.get_conn(db_path) as conn:
        for job_id in running:
            job = database.get_job(conn, job_id)
            assert job["status"] == "failed"
            assert job["error_code"] == "INTERNAL_ERROR"
            assert "restarted" in job["error_message"]
            statuses = sorted(database.get_job_image_statuses(conn, job_id).values())
            assert statuses == ["failed", "scored"]  # finished work is kept
        assert database.get_job(conn, finished)["status"] == "completed"


def test_fail_interrupted_jobs_is_a_no_op_when_nothing_is_running(tmp_path):
    db_path = tmp_path / "t.db"
    database.init_db(db_path)
    with database.get_conn(db_path) as conn:
        assert database.fail_interrupted_jobs(conn) == []


def test_startup_marks_interrupted_job_failed_and_results_are_readable(tmp_path):
    settings = Settings(
        db_path=tmp_path / "t.db",
        upload_dir=tmp_path / "raw",
        processed_dir=tmp_path / "processed",
    )
    database.init_db(settings.db_path)
    job_id = "00000000-0000-4000-8000-000000000001"
    _seed_job(settings.db_path, job_id, "analyzing")

    with TestClient(create_app(settings)) as client:
        status = client.get(f"/api/v1/jobs/{job_id}")
        assert status.status_code == 200
        body = status.json()
        assert body["status"] == "failed"
        assert body["error"]["code"] == "INTERNAL_ERROR"
        # A failed job is terminal, so the UI can fetch its results instead of polling forever.
        assert client.get(f"/api/v1/jobs/{job_id}/results").status_code == 200


def test_openapi_has_unique_operation_ids():
    """Each router is mounted once; a duplicate mount makes FastAPI warn on /openapi.json."""
    client = TestClient(create_app(Settings()))
    with warnings.catch_warnings():
        warnings.simplefilter("error")
        schema = client.get("/openapi.json").json()
    ids = [op["operationId"] for path in schema["paths"].values() for op in path.values()]
    assert len(ids) == len(set(ids))
