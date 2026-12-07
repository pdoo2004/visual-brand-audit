"""Tests for the CSV result export (SCRUM-164 / task 7.12)."""

from __future__ import annotations

import csv
import io
import uuid
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from brandlens.api import db as database
from brandlens.api.app import create_app
from brandlens.api.config import Settings
from brandlens.api.export import COLUMNS, results_to_csv, safe_cell
from brandlens.api.results import build_job_results

CRITERIA = ["exposure_brightness", "tone"]


def _criterion(cid: str, score: float | None, **kw) -> dict:
    base = {
        "criterion_id": cid,
        "score": score,
        "weight": 0.5,
        "source": "cv",
        "label": None,
        "explanation": f"{cid} explanation",
        "evidence": ["mean luminance 120", "clipped 1%"],
        "availability": "ok" if score is not None else "unavailable_needs_review",
    }
    base.update(kw)
    return base


def _seed(db_path: Path, status: str = "completed") -> tuple[str, dict[str, str]]:
    """A finished job: one scored image, one filtered out, one failed, plus feedback."""
    job_id = str(uuid.uuid4())
    with database.get_conn(db_path) as conn:
        database.create_job(conn, job_id=job_id, rubric_id="default-v1-draft")
        database.insert_job_criteria(conn, job_id, CRITERIA)
        ids = {
            name: database.create_image(
                conn, job_id=job_id, ordinal=i, source=source
            )
            for i, (name, source) in enumerate(
                [
                    ("scored", "upload:hero.jpg"),
                    ("filtered", "https://example.com/logo.png"),
                    ("failed", "upload:broken.jpg"),
                ]
            )
        }
        database.save_image_result(
            conn,
            ids["scored"],
            status="partial",
            overall_score=72.5,
            flagged=True,
            criteria=[
                _criterion("exposure_brightness", 72.5),
                _criterion("tone", None, source="vlm", explanation="Model timed out."),
            ],
        )
        database.save_image_result(
            conn, ids["filtered"], status="filtered_out", reject_reason="too_small"
        )
        database.save_image_result(
            conn, ids["failed"], status="failed", error_code="LOAD_ERROR", error_message="bad file"
        )
        database.insert_feedback(
            conn, image_id=ids["scored"], verdict="disagree", comment="Looks fine to me"
        )
        database.set_job_status(conn, job_id, status)
    return job_id, ids


def _read(content: bytes) -> list[dict[str, str]]:
    text = content.decode("utf-8-sig")
    return list(csv.DictReader(io.StringIO(text, newline="")))


@pytest.fixture
def settings(tmp_path: Path) -> Settings:
    return Settings(
        db_path=tmp_path / "t.db",
        upload_dir=tmp_path / "raw",
        processed_dir=tmp_path / "processed",
    )


@pytest.fixture
def client(settings: Settings):
    with TestClient(create_app(settings)) as c:
        yield c


# ---- the CSV itself -------------------------------------------------------------------


def test_csv_has_one_row_per_image_criterion_and_keeps_images_without_criteria(settings):
    database.init_db(settings.db_path)
    job_id, ids = _seed(settings.db_path)
    with database.get_conn(settings.db_path) as conn:
        results = build_job_results(conn, job_id)
    rows = _read(results_to_csv(results))

    assert list(rows[0].keys()) == list(COLUMNS)
    # scored image: 2 criteria; filtered: 1 row; failed: 1 row
    assert len(rows) == 4
    assert [r["image_id"] for r in rows] == [ids["scored"]] * 2 + [ids["filtered"], ids["failed"]]


def test_csv_includes_identifiers_scores_explanations_and_feedback(settings):
    database.init_db(settings.db_path)
    job_id, _ = _seed(settings.db_path)
    with database.get_conn(settings.db_path) as conn:
        results = build_job_results(conn, job_id)
    brightness, tone, filtered, failed = _read(results_to_csv(results))

    assert brightness["job_id"] == job_id
    assert brightness["rubric_id"] == "default-v1-draft"
    assert brightness["source"] == "upload:hero.jpg"
    assert brightness["image_status"] == "partial"
    assert brightness["overall_score"] == "72.5"
    assert brightness["flagged"] == "yes"
    assert brightness["criterion_id"] == "exposure_brightness"
    assert brightness["criterion_score"] == "72.5"
    assert brightness["criterion_explanation"] == "exposure_brightness explanation"
    assert brightness["criterion_evidence"] == "mean luminance 120 | clipped 1%"
    assert brightness["reviewer_verdict"] == "disagree"
    assert brightness["reviewer_comment"] == "Looks fine to me"

    # An unavailable criterion has a blank score and says why it needs review.
    assert tone["criterion_score"] == ""
    assert tone["criterion_availability"] == "unavailable_needs_review"
    assert tone["criterion_explanation"] == "Model timed out."

    assert filtered["image_status"] == "filtered_out"
    assert filtered["reject_reason"] == "too_small"
    assert filtered["criterion_id"] == ""
    assert filtered["flagged"] == "no"
    assert failed["error_code"] == "LOAD_ERROR"
    assert failed["error_message"] == "bad file"


@pytest.mark.parametrize("text", ["=1+1", "+cmd", "-2+3", "@SUM(A1)", "\tTAB", "\rCR"])
def test_formula_like_text_is_neutralised(text):
    assert safe_cell(text) == "'" + text


@pytest.mark.parametrize("text", ["plain", "upload:a.jpg", "", "a=b", "78.5"])
def test_ordinary_text_is_unchanged(text):
    assert safe_cell(text) == text


def test_none_is_a_blank_cell():
    assert safe_cell(None) == ""


def test_hostile_source_and_explanation_are_neutralised_in_the_file(settings):
    database.init_db(settings.db_path)
    job_id = str(uuid.uuid4())
    with database.get_conn(settings.db_path) as conn:
        database.create_job(conn, job_id=job_id, rubric_id="default-v1-draft")
        database.insert_job_criteria(conn, job_id, ["tone"])
        image_id = database.create_image(
            conn, job_id=job_id, ordinal=0, source="=HYPERLINK(\"http://evil\")"
        )
        database.save_image_result(
            conn,
            image_id,
            status="scored",
            overall_score=50.0,
            criteria=[_criterion("tone", 50.0, source="vlm", explanation="@evil, with comma")],
        )
        database.set_job_status(conn, job_id, "completed")
        results = build_job_results(conn, job_id)
    (row,) = _read(results_to_csv(results))
    assert row["source"].startswith("'=")
    assert row["criterion_explanation"] == "'@evil, with comma"  # comma stays inside one cell


def test_csv_starts_with_a_utf8_bom_for_excel(settings):
    database.init_db(settings.db_path)
    job_id, _ = _seed(settings.db_path)
    with database.get_conn(settings.db_path) as conn:
        content = results_to_csv(build_job_results(conn, job_id))
    assert content.startswith(b"\xef\xbb\xbf")


def test_empty_job_exports_header_only(settings):
    database.init_db(settings.db_path)
    job_id = str(uuid.uuid4())
    with database.get_conn(settings.db_path) as conn:
        database.create_job(conn, job_id=job_id, rubric_id="default-v1-draft")
        database.set_job_status(conn, job_id, "completed")
        content = results_to_csv(build_job_results(conn, job_id))
    assert _read(content) == []
    assert content.decode("utf-8-sig").splitlines() == [",".join(COLUMNS)]


# ---- the endpoint ---------------------------------------------------------------------


@pytest.mark.regression  # SCRUM-164: results can be exported
def test_export_endpoint_returns_a_csv_download(client, settings):
    job_id, ids = _seed(settings.db_path)
    response = client.get(f"/api/v1/jobs/{job_id}/export?format=csv")
    assert response.status_code == 200
    assert response.headers["content-type"].startswith("text/csv")
    disposition = response.headers["content-disposition"]
    assert disposition.startswith("attachment;")
    assert f"brandlens-results-{job_id[:8]}.csv" in disposition
    assert response.headers["cache-control"] == "no-store"
    rows = _read(response.content)
    assert {r["image_id"] for r in rows} == set(ids.values())


def test_export_defaults_to_csv(client, settings):
    job_id, _ = _seed(settings.db_path)
    assert client.get(f"/api/v1/jobs/{job_id}/export").status_code == 200


def test_export_matches_the_results_endpoint(client, settings):
    job_id, _ = _seed(settings.db_path)
    results = client.get(f"/api/v1/jobs/{job_id}/results").json()
    rows = _read(client.get(f"/api/v1/jobs/{job_id}/export").content)
    scored = [r for r in results["images"] if r["criteria"]]
    assert len(rows) == sum(len(r["criteria"]) for r in scored) + (
        len(results["images"]) - len(scored)
    )


def test_export_of_unknown_job_is_404(client):
    response = client.get(f"/api/v1/jobs/{uuid.uuid4()}/export")
    assert response.status_code == 404
    assert response.json()["detail"]["code"] == "NOT_FOUND"


def test_export_with_malformed_job_id_is_404(client):
    assert client.get("/api/v1/jobs/not-a-uuid/export").status_code == 404


def test_export_while_job_is_running_is_409(client, settings):
    job_id, _ = _seed(settings.db_path, status="analyzing")
    response = client.get(f"/api/v1/jobs/{job_id}/export")
    assert response.status_code == 409
    assert response.json()["detail"]["code"] == "JOB_NOT_FINISHED"


def test_export_rejects_unsupported_format(client, settings):
    job_id, _ = _seed(settings.db_path)
    response = client.get(f"/api/v1/jobs/{job_id}/export?format=pdf")
    assert response.status_code == 422
    assert response.json()["detail"]["code"] == "VALIDATION_ERROR"
