"""Tests for GET /api/v1/images/{image_id}/file: the results UI shows the uploaded picture."""

from __future__ import annotations

import io
import uuid
from pathlib import Path

import pytest
from fastapi.testclient import TestClient
from PIL import Image

from brandlens.api import db as database
from brandlens.api.app import create_app
from brandlens.api.config import Settings


@pytest.fixture
def client(tmp_path: Path):
    settings = Settings(
        db_path=tmp_path / "test.db",
        upload_dir=tmp_path / "raw",
        processed_dir=tmp_path / "processed",
        rubric_path=Path("config/brand_standards.json"),
    )
    with TestClient(create_app(settings)) as c:
        c.db_path = settings.db_path
        c.tmp = tmp_path
        c.upload_dir = settings.upload_dir

        yield c


def _jpeg_bytes() -> bytes:
    buffer = io.BytesIO()
    Image.new("RGB", (64, 48), (200, 120, 40)).save(buffer, format="JPEG")
    return buffer.getvalue()

def _write_upload(client, name: str, data: bytes) -> Path:
    """Write a file where real uploads are stored (inside the upload dir)."""
    client.upload_dir.mkdir(parents=True, exist_ok=True)
    path = client.upload_dir / name
    path.write_bytes(data)
    return path

def _add_image(client, raw_path: Path | None) -> str:
    job_id = str(uuid.uuid4())
    with database.get_conn(client.db_path) as conn:
        database.create_job(conn, job_id=job_id, rubric_id="default-v1-draft")
        return database.create_image(
            conn, job_id=job_id, ordinal=0, source="upload:a.jpg",
            raw_path=str(raw_path) if raw_path else None,
        )


def test_returns_the_original_bytes_with_the_right_type(client):
    path = _write_upload(client, "a.jpg", _jpeg_bytes())
    image_id = _add_image(client, path)

    response = client.get(f"/api/v1/images/{image_id}/file")

    assert response.status_code == 200
    assert response.headers["content-type"] == "image/jpeg"
    assert response.headers["x-content-type-options"] == "nosniff"
    assert response.headers["cache-control"] == "no-store"
    assert response.content == path.read_bytes()


def test_content_type_follows_the_bytes_not_the_file_name(client):
    buffer = io.BytesIO()
    Image.new("RGB", (8, 8)).save(buffer, format="PNG")
    path = _write_upload(client, "photo.jpg", buffer.getvalue())  # named .jpg but actually a PNG
    image_id = _add_image(client, path)

    assert client.get(f"/api/v1/images/{image_id}/file").headers["content-type"] == "image/png"

def test_unknown_malformed_and_missing_file_are_all_404(client):
    missing = _add_image(client, client.tmp / "gone.jpg")  # row exists, file does not
    no_path = _add_image(client, None)
    for image_id in (str(uuid.uuid4()), "not-a-uuid", missing, no_path):
        response = client.get(f"/api/v1/images/{image_id}/file")
        assert response.status_code == 404, image_id
        assert response.json()["detail"]["code"] == "NOT_FOUND"


def test_a_file_that_is_not_an_image_is_not_served(client):
    path = _write_upload(client, "notes.jpg", b"<script>alert(1)</script>")
    image_id = _add_image(client, path)

    assert client.get(f"/api/v1/images/{image_id}/file").status_code == 404


def test_file_removed_between_validation_and_open_returns_404(client, monkeypatch):
    path = _write_upload(client, "a.jpg", _jpeg_bytes())
    image_id = _add_image(client, path)
    open_file = Path.open

    def remove_before_open(self, *args, **kwargs):
        if self == path.resolve():
            self.unlink()
        return open_file(self, *args, **kwargs)

    monkeypatch.setattr(Path, "open", remove_before_open)
    response = client.get(f"/api/v1/images/{image_id}/file")
    assert response.status_code == 404
    assert response.json()["detail"]["code"] == "NOT_FOUND"


def test_upload_then_fetch_round_trip(client):
    data = _jpeg_bytes()
    accepted = client.post(
        "/api/v1/analyses/uploads",
        files=[("files", ("shot.jpg", data, "image/jpeg"))],
        data={"rubric_id": "default-v1-draft"},
    )
    assert accepted.status_code == 202
    job_id = accepted.json()["job_id"]

    results = client.get(f"/api/v1/jobs/{job_id}/results").json()
    image_id = results["images"][0]["image_id"]
    response = client.get(f"/api/v1/images/{image_id}/file")

    assert response.status_code == 200
    assert response.content == data

def test_a_file_outside_the_upload_dir_is_not_served(client):
    outside = client.tmp / "outside" / "secret.jpg"  # tmp_path/outside is not under tmp_path/raw
    outside.parent.mkdir()
    outside.write_bytes(_jpeg_bytes())
    image_id = _add_image(client, outside)

    assert client.get(f"/api/v1/images/{image_id}/file").status_code == 404
