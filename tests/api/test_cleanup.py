"""SCRUM-242 regression cases for terminal-job image file cleanup."""

from __future__ import annotations

import io
from datetime import UTC, datetime, timedelta
from pathlib import Path
from uuid import uuid4

import pytest
from fastapi.testclient import TestClient
from PIL import Image

from brandlens.api import db as database
from brandlens.api.app import create_app
from brandlens.api.cleanup import clean_expired_jobs
from brandlens.api.config import Settings


def _png() -> bytes:
    buffer = io.BytesIO()
    Image.new("RGB", (120, 120), "gray").save(buffer, format="PNG")
    return buffer.getvalue()


def _settings(tmp_path: Path) -> Settings:
    return Settings(
        db_path=tmp_path / "test.db",
        upload_dir=tmp_path / "raw",
        processed_dir=tmp_path / "processed",
        enable_job_file_cleanup=True,
    )


def _create_job(client: TestClient) -> str:
    response = client.post(
        "/api/v1/analyses/uploads",
        data={"rubric_id": "default-v1-draft", "criterion_ids": ["contrast"]},
        files=[("files", ("image.png", _png(), "image/png"))],
    )
    assert response.status_code == 202, response.text
    return response.json()["job_id"]


def test_cleanup_after_finished_job_preserves_results(tmp_path: Path):
    settings = _settings(tmp_path)
    with TestClient(create_app(settings)) as client:
        job = _create_job(client)
        assert (settings.upload_dir / job).is_dir()
        assert (settings.processed_dir / job).is_dir()
        before = client.get(f"/api/v1/jobs/{job}/results").json()
        image_id = before["images"][0]["image_id"]
        feedback_url = f"/api/v1/images/{image_id}/feedback"
        saved = client.post(feedback_url, json={"verdict": "agree", "comment": "Keep this"})
        assert saved.status_code == 201, saved.text
        feedback_before = client.get(feedback_url).json()
        before = client.get(f"/api/v1/jobs/{job}/results").json()
        assert client.delete(f"/api/v1/jobs/{job}/files").status_code == 204
        assert not (settings.upload_dir / job).exists()
        assert not (settings.processed_dir / job).exists()
        after = client.get(f"/api/v1/jobs/{job}/results").json()
        assert after == before
        assert client.get(feedback_url).json() == feedback_before
        assert client.delete(f"/api/v1/jobs/{job}/files").status_code == 204
        with database.get_conn(settings.db_path) as conn:
            image = database.get_job_images(conn, job)[0]
            assert image["raw_path"] is None
            assert image["processed_path"] is None
        assert client.get(f"/api/v1/images/{after['images'][0]['image_id']}/file").status_code == 404


def test_active_job_not_deleted(tmp_path: Path):
    settings = _settings(tmp_path)
    with TestClient(create_app(settings)) as client:
        with database.get_conn(settings.db_path) as conn:
            job = str(uuid4())
            database.create_job(conn, job_id=job, rubric_id="default-v1-draft")
        folder = settings.upload_dir / job
        folder.mkdir(parents=True)
        (folder / "keep.txt").write_text("keep")
        assert client.delete(f"/api/v1/jobs/{job}/files").status_code == 409
        assert (folder / "keep.txt").exists()


def test_cleanup_disabled_by_default(tmp_path: Path):
    settings = Settings(db_path=tmp_path / "test.db")
    with TestClient(create_app(settings)) as client:
        assert client.delete("/api/v1/jobs/00000000-0000-0000-0000-000000000000/files").status_code == 403


def test_cleanup_reports_unknown_or_invalid_job(tmp_path: Path):
    with TestClient(create_app(_settings(tmp_path))) as client:
        for job in ("invalid-uuid", str(uuid4())):
            assert client.delete(f"/api/v1/jobs/{job}/files").status_code == 404


def test_cleanup_rejects_unsafe_target_before_deleting_other_files(tmp_path: Path):
    settings = _settings(tmp_path)
    with TestClient(create_app(settings)) as client:
        job = _create_job(client)
        raw_file = next((settings.upload_dir / job).iterdir())
        target = settings.processed_dir / job
        next(target.iterdir()).unlink()
        target.rmdir()
        target.write_text("unexpected file")
        response = client.delete(f"/api/v1/jobs/{job}/files")
        assert response.status_code == 500
        assert response.json() == {"detail": "Could not discard job files"}
        assert target.read_text() == "unexpected file"
        assert raw_file.is_file()


def test_cleanup_rejects_symlinked_job_directory(tmp_path: Path):
    settings = _settings(tmp_path)
    outside = tmp_path / "outside"
    outside.mkdir()
    marker = outside / "keep.txt"
    marker.write_text("keep")
    with TestClient(create_app(settings)) as client:
        job = _create_job(client)
        target = settings.processed_dir / job
        target.rename(target.with_name("moved"))
        try:
            target.symlink_to(outside, target_is_directory=True)
        except (NotImplementedError, OSError):
            pytest.skip("Directory symlinks are unavailable")
        assert client.delete(f"/api/v1/jobs/{job}/files").status_code == 500
        assert marker.read_text() == "keep"
        assert any((settings.upload_dir / job).iterdir())


def test_expiry_only_cleans_old_terminal_jobs(tmp_path: Path):
    settings = _settings(tmp_path)
    with TestClient(create_app(settings)) as client:
        old = _create_job(client)
        fresh = _create_job(client)
        active = str(uuid4())
        active_dir = settings.upload_dir / active
        active_dir.mkdir()
        (active_dir / "keep.txt").write_text("active")
        prior = (datetime.now(UTC) - timedelta(days=2)).strftime("%Y-%m-%dT%H:%M:%S.%f")[:-3] + "Z"
        with database.get_conn(settings.db_path) as conn:
            database.create_job(conn, job_id=active, rubric_id="default-v1-draft")
            database.set_job_status(conn, active, "analyzing")
            conn.execute("UPDATE jobs SET updated_at = ? WHERE job_id IN (?, ?)", (prior, old, active))
        cleaned = clean_expired_jobs(
            db_path=settings.db_path,
            upload_dir=settings.upload_dir,
            processed_dir=settings.processed_dir,
        )
        assert cleaned == 1
        assert not (settings.upload_dir / old).exists()
        assert (settings.upload_dir / fresh).exists()
        assert (active_dir / "keep.txt").read_text() == "active"
        assert clean_expired_jobs(
            db_path=settings.db_path,
            upload_dir=settings.upload_dir,
            processed_dir=settings.processed_dir,
        ) == 0
