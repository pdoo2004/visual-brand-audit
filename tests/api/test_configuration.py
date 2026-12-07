"""Integration checks for read-only brand configuration retrieval."""

from __future__ import annotations

import json
from dataclasses import replace

from fastapi.testclient import TestClient

from brandlens.api.app import create_app
from brandlens.api.config import Settings


def test_configuration_endpoint_returns_actual_file(tmp_path):
    path = tmp_path / "brand_standards.json"
    payload = {
        "rubric_id": "example",
        "brand_palette": ["#FFFFFF"],
        "criteria": [{"criterion_id": "brightness", "settings": {"limit": 12}}],
    }
    path.write_text(json.dumps(payload), encoding="utf-8")
    settings = replace(
        Settings(),
        rubric_path=path,
        db_path=tmp_path / "brandlens.db",
        upload_dir=tmp_path / "raw",
        processed_dir=tmp_path / "processed",
        analyzer="placeholder",
    )
    with TestClient(create_app(settings)) as client:
        response = client.get("/api/v1/configuration")
        assert response.status_code == 200
        assert response.json() == payload
        assert client.post("/api/v1/configuration", json=payload).status_code == 405


def test_configuration_endpoint_rejects_invalid_file(tmp_path):
    path = tmp_path / "invalid.json"
    path.write_text("{broken", encoding="utf-8")
    settings = replace(
        Settings(),
        rubric_path=path,
        db_path=tmp_path / "brandlens.db",
        upload_dir=tmp_path / "raw",
        processed_dir=tmp_path / "processed",
        analyzer="placeholder",
    )
    with TestClient(create_app(settings)) as client:
        response = client.get("/api/v1/configuration")
        assert response.status_code == 500
        assert response.json()["detail"]["code"] == "INTERNAL_ERROR"


def test_configuration_catalog_lists_rubrics_and_reads_selected_file(tmp_path):
    directory = tmp_path / "config"
    nested = directory / "test_config"
    nested.mkdir(parents=True)
    active = directory / "brand_standards.json"
    alternate = directory / "alternate.json"
    rubric = {"schema_version": "1.1.0", "rubric_id": "active", "name": "Active rubric", "criteria": []}
    active.write_text(json.dumps(rubric), encoding="utf-8")
    selected = {**rubric, "rubric_id": "alternate", "name": "Alternate rubric"}
    alternate.write_text(json.dumps(selected), encoding="utf-8")
    (nested / "test.json").write_text(json.dumps(selected), encoding="utf-8")
    (directory / "brand_standards.schema.json").write_text("{}", encoding="utf-8")
    (tmp_path / "outside.json").write_text(json.dumps(selected), encoding="utf-8")
    settings = replace(
        Settings(), rubric_path=active, db_path=tmp_path / "database.db",
        upload_dir=tmp_path / "raw", processed_dir=tmp_path / "processed",
        analyzer="placeholder",
    )
    with TestClient(create_app(settings)) as client:
        catalog = client.get("/api/v1/configuration/files")
        assert catalog.status_code == 200
        assert catalog.json() == {
            "active": "brand_standards.json",
            "files": ["alternate.json", "brand_standards.json"],
            "names": {"alternate.json": "Alternate rubric", "brand_standards.json": "Active rubric"},
            "analyzer": "placeholder",
        }
        response = client.get("/api/v1/configuration", params={"filename": "alternate.json"})
        assert response.status_code == 200
        assert response.json() == selected
        for filename in ("../outside.json", "brand_standards.schema.json", "test_config/test.json"):
            assert client.get("/api/v1/configuration", params={"filename": filename}).status_code == 404
        assert client.get("/api/v1/configuration").json() == rubric


def test_save_configuration_disabled_by_default(tmp_path, monkeypatch):
    monkeypatch.delenv("BRANDLENS_ENABLE_CONFIG_SAVE", raising=False)
    path = tmp_path / "brand_standards.json"
    path.write_text("{}", encoding="utf-8")
    settings = replace(
        Settings(), rubric_path=path, db_path=tmp_path / "database.db",
        upload_dir=tmp_path / "raw", processed_dir=tmp_path / "processed",
        analyzer="placeholder",
    )
    with TestClient(create_app(settings)) as client:
        resp = client.post("/api/v1/configuration/saved", json={"filename": "my-brand", "configuration": {}})
        assert resp.status_code == 403
        assert list(tmp_path.glob("brand_standards_my-brand_*.json")) == []


def test_save_creates_unique_file_and_never_overwrites(tmp_path, monkeypatch):
    monkeypatch.setenv("BRANDLENS_ENABLE_CONFIG_SAVE", "1")
    path = tmp_path / "brand_standards.json"
    original = Settings().rubric_path.read_text(encoding="utf-8")
    path.write_text(original, encoding="utf-8")
    settings = replace(
        Settings(), rubric_path=path, db_path=tmp_path / "database.db",
        upload_dir=tmp_path / "raw", processed_dir=tmp_path / "processed",
        analyzer="placeholder",
    )
    payload = {"filename": "my brand", "configuration": {**json.loads(original), "name": "My brand"}}
    with TestClient(create_app(settings)) as client:
        first = client.post("/api/v1/configuration/saved", json=payload)
        second = client.post("/api/v1/configuration/saved", json=payload)
        catalog = client.get("/api/v1/configuration/files")
        assert first.status_code == 201, first.json()
        assert second.status_code == 201, second.json()
        name1, name2 = first.json()["filename"], second.json()["filename"]
        reopened = client.get("/api/v1/configuration", params={"filename": name1})
        assert reopened.json() == payload["configuration"]
    assert name1 != name2
    assert set(catalog.json()["files"]) == {path.name, name1, name2}
    assert name1.startswith("brand_standards_my-brand_")
    assert json.loads((tmp_path / name1).read_text(encoding="utf-8")) == payload["configuration"]
    assert path.read_text(encoding="utf-8") == original
