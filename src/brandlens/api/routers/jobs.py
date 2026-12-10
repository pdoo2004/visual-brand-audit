"""Upload submission and job-status polling endpoints.

POST /api/v1/analyses/uploads      →  202 JobAccepted
GET  /api/v1/jobs/{job_id}         →  200 JobStatus
GET  /api/v1/jobs/{job_id}/results →  200 JobResults (409 while the job is still running)
GET  /api/v1/jobs/{job_id}/export?format=csv →  200 CSV download (same 404/409 rules)
"""

from __future__ import annotations

import io
import json
import logging
import re
import uuid
import warnings
from datetime import UTC, datetime
from pathlib import Path
from uuid import UUID

from fastapi import (
    APIRouter,
    BackgroundTasks,
    File,
    Form,
    HTTPException,
    Request,
    UploadFile,
)
from fastapi.responses import Response
from PIL import Image
from pydantic import ValidationError

from brandlens.api import db as database
from brandlens.api.analysis import PipelineAnalyzer
from brandlens.api.cleanup import (
    JobNotFound,
    JobStillRunning,
    UnsafeJobStorage,
    clean_job_files,
)
from brandlens.api.export import results_to_csv
from brandlens.api.results import build_job_results
from brandlens.api.routers.configuration import read_catalog_configuration
from brandlens.api.schemas import (
    ErrorBody,
    ErrorCode,
    InputType,
    JobAccepted,
    JobProgress,
    JobResults,
    JobState,
    JobStatus,
    RejectedUpload,
    UploadRequest,
)
from brandlens.api.schemas.requests import AnalysisOptions
from brandlens.api.worker import run_job
from brandlens.config import ConfigurationError, load_cv_config

log = logging.getLogger(__name__)

router = APIRouter(prefix="/api/v1", tags=["jobs"])

def _sniff_is_image(head: bytes) -> bool:
    """True for JPEG/PNG/WebP, judged by the file's own bytes (client Content-Type is not trusted)."""
    if head.startswith((b"\xff\xd8\xff", b"\x89PNG\r\n\x1a\n")):
        return True
    return head[:4] == b"RIFF" and head[8:12] == b"WEBP"


def _exceeds_pixel_limit(data: bytes, max_pixels: int) -> bool:
    """True if the image's declared size is over max_pixels.

    Only the header is read (no decoding), so a small file that claims a huge canvas is
    caught here at almost no cost. A file Pillow cannot parse is not rejected here: it
    still fails per image in the worker, as before.
    """
    try:
        with warnings.catch_warnings():
            warnings.simplefilter("ignore", Image.DecompressionBombWarning)
            with Image.open(io.BytesIO(data)) as image:
                width, height = image.size
    except Image.DecompressionBombError:
        return True
    except (OSError, ValueError, SyntaxError):
        return False
    return width * height > max_pixels


def _display_name(name: str | None) -> str:
    """Filename safe to show and to use on disk: no directories, no odd characters."""
    base = re.split(r"[\\/]", name or "")[-1]
    return re.sub(r"[^\w.\- ]", "_", base).strip()[:150] or "unnamed"


_REJECT_STATUS = {
    ErrorCode.FILE_TOO_LARGE: 413,
    ErrorCode.UNSUPPORTED_FILE_TYPE: 415,
}


def _read_rubric(rubric_path: Path) -> dict:
    try:
        return json.loads(rubric_path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as exc:
        # The reason can contain server file paths: log it, don't send it to the client.
        log.error("could not read rubric file %s: %s", rubric_path, exc)
        raise HTTPException(
            status_code=500,
            detail=_error(ErrorCode.INTERNAL_ERROR, "The rubric could not be loaded."),
        ) from exc


def _error(code: ErrorCode, message: str) -> dict:
    return ErrorBody(code=code, message=message).model_dump()


def resolve_criteria(
    rubric_path: Path, rubric_id: str, criterion_ids: list[str] | None, *, rubric: dict | None = None
) -> list[str]:
    """Criteria to evaluate: the caller's subset, or every rubric criterion if none given.

    Always checks the rubric id, and rejects any criterion the rubric does not define,
    so an invalid request is refused before a job is created. Used by both endpoints.
    """
    if rubric is None:
        rubric = _read_rubric(rubric_path)
    if rubric.get("rubric_id") != rubric_id:
        raise HTTPException(
            status_code=422,
            detail=_error(
                ErrorCode.VALIDATION_ERROR,
                f"rubric_id {rubric_id!r} not found. Available: {rubric.get('rubric_id')!r}",
            ),
        )
    valid = [c["criterion_id"] for c in rubric.get("criteria", [])]
    if criterion_ids is None:
        return valid
    unknown = sorted(set(criterion_ids) - set(valid))
    if unknown:
        raise HTTPException(
            status_code=422,
            detail=_error(
                ErrorCode.VALIDATION_ERROR, "Unknown criterion IDs: " + ", ".join(unknown)
            ),
        )
    return criterion_ids


def resolve_job_analysis(request: Request, options: AnalysisOptions):
    rubric_path: Path = request.app.state.rubric_path
    analyzer = getattr(request.app.state, "analyzer", None)
    document = options.rubric
    if document is None and options.rubric_filename is not None:
        document = read_catalog_configuration(rubric_path, options.rubric_filename)
    if document is None:
        return resolve_criteria(rubric_path, options.rubric_id, options.criterion_ids), analyzer

    try:
        configuration = load_cv_config(document)
        # Fail at submit time for bad VLM tones, not per-image during analysis.
        from brandlens.pipeline import _check_vlm_entry

        for entry in configuration[0].get("criteria", []):
            if entry.get("method") == "vlm":
                _check_vlm_entry(entry)
    except ConfigurationError as exc:
        raise HTTPException(
            status_code=422, detail=_error(ErrorCode.VALIDATION_ERROR, str(exc))
        ) from exc
    criteria = resolve_criteria(
        rubric_path, options.rubric_id, options.criterion_ids, rubric=configuration[0]
    )
    if isinstance(analyzer, PipelineAnalyzer):
        analyzer = analyzer.with_configuration(configuration, request.app.state.settings)
    return criteria, analyzer


@router.post(
    "/analyses/uploads",
    status_code=202,
    response_model=JobAccepted,
    summary="Submit images for brand analysis",
    response_description="Job accepted; poll status_url for progress.",
)
async def submit_upload(
    request: Request,
    background_tasks: BackgroundTasks,
    files: list[UploadFile] = File(..., description="JPEG, PNG, or WEBP images"),  # noqa: B008
    rubric_id: str = Form(..., description="Rubric identifier, e.g. 'default-v1-draft'"),
    criterion_ids: list[str] | None = Form(  # noqa: B008
        default=None,
        description="Criterion subset to evaluate (omit to use all rubric criteria)",
    ),
    rubric_filename: str | None = Form(default=None),
    rubric_json: str | None = Form(
        default=None,
        description="Optional full rubric JSON for a personal/one-off configuration",
    ),
) -> JobAccepted:
    db_path: Path = request.app.state.db_path
    upload_dir: Path = request.app.state.upload_dir
    processed_dir: Path = request.app.state.processed_dir
    limits = request.app.state.settings

    rubric_document = None
    if rubric_json is not None and rubric_json.strip():
        if len(rubric_json.encode("utf-8")) > 100_000:
            raise HTTPException(
                status_code=413,
                detail=_error(ErrorCode.VALIDATION_ERROR, "Configuration exceeds 100 KB."),
            )
        try:
            parsed = json.loads(rubric_json)
        except json.JSONDecodeError as exc:
            raise HTTPException(
                status_code=422,
                detail=_error(ErrorCode.VALIDATION_ERROR, f"Invalid rubric_json: {exc}"),
            ) from exc
        if not isinstance(parsed, dict):
            raise HTTPException(
                status_code=422,
                detail=_error(ErrorCode.VALIDATION_ERROR, "rubric_json must be a JSON object."),
            )
        rubric_document = parsed

    # Validate non-file form fields with the existing Pydantic schema.
    try:
        opts = UploadRequest(
            rubric_id=rubric_id,
            rubric_filename=rubric_filename,
            rubric=rubric_document,
            criterion_ids=criterion_ids or None,
        )
    except ValidationError as exc:
        raise HTTPException(
            status_code=422,
            detail=_error(ErrorCode.VALIDATION_ERROR, str(exc)),
        )

    if not files:
        raise HTTPException(
            status_code=422,
            detail=_error(ErrorCode.VALIDATION_ERROR, "At least one file is required."),
        )

    if len(files) > limits.max_files_per_request:
        raise HTTPException(
            status_code=422,
            detail=_error(
                ErrorCode.VALIDATION_ERROR,
                f"Too many files: {len(files)}. The limit is {limits.max_files_per_request} "
                "per request.",
            ),
        )

    # Check the rubric and criteria now, before any file is read or stored.
    criteria, analyzer = resolve_job_analysis(request, opts)

    max_file_mb = limits.max_file_bytes // (1024 * 1024)
    max_pixels_mp = limits.max_image_pixels // 1_000_000

    # Validate each file on its own: keep the good ones, report the bad ones.
    pending: list[tuple[str, bytes]] = []  # (display filename, data)
    rejected: list[RejectedUpload] = []
    total_bytes = 0
    for f in files:
        name = _display_name(f.filename)
        data = await f.read(limits.max_file_bytes + 1)
        total_bytes += max(f.size or 0, len(data))
        if total_bytes > limits.max_total_bytes:
            raise HTTPException(
                status_code=413,
                detail=_error(
                    ErrorCode.FILE_TOO_LARGE,
                    f"Request exceeds the {limits.max_total_bytes // (1024 * 1024)} MB "
                    "total upload limit.",
                ),
            )
        if len(data) > limits.max_file_bytes:
            rejected.append(RejectedUpload(
                filename=name,
                code=ErrorCode.FILE_TOO_LARGE,
                message=f"File exceeds the {max_file_mb} MB per-file limit.",
            ))
        elif not data:
            rejected.append(RejectedUpload(
                filename=name, code=ErrorCode.VALIDATION_ERROR, message="File is empty."
            ))
        elif not _sniff_is_image(data[:16]):
            rejected.append(RejectedUpload(
                filename=name,
                code=ErrorCode.UNSUPPORTED_FILE_TYPE,
                message="Not a supported image. Use JPEG, PNG, or WebP.",
            ))
        elif _exceeds_pixel_limit(data, limits.max_image_pixels):
            rejected.append(RejectedUpload(
                filename=name,
                code=ErrorCode.VALIDATION_ERROR,
                message=f"Image is too large in pixels. The limit is {max_pixels_mp} MP.",
            ))
        else:
            pending.append((name, data))

    if not pending:
        first = rejected[0]
        body = ErrorBody(
            code=first.code,
            message=f"No valid images in the upload. {first.filename!r}: {first.message}",
            details=[r.model_dump(mode="json") for r in rejected],
        ).model_dump(mode="json")
        raise HTTPException(status_code=_REJECT_STATUS.get(first.code, 422), detail=body)

    # Generate job UUID upfront so we can use it as the upload subdirectory.
    job_id = str(uuid.uuid4())
    job_raw_dir = upload_dir / job_id
    job_raw_dir.mkdir(parents=True, exist_ok=True)

    # Save files to disk under the job directory.
    saved: list[tuple[str, Path]] = []  # (source string, raw_path)
    for ordinal, (filename, data) in enumerate(pending):
        raw_path = job_raw_dir / f"{ordinal:04d}_{filename}"
        raw_path.write_bytes(data)
        saved.append((f"upload:{filename}", raw_path))

    # Insert job, criteria, and image rows inside a single transaction.
    created_at = datetime.now(UTC)
    with database.get_conn(db_path) as conn:
        database.create_job(conn, job_id=job_id, rubric_id=opts.rubric_id)
        database.insert_job_criteria(conn, job_id, criteria)
        image_records: list[tuple[str, Path]] = []
        for ordinal, (source, raw_path) in enumerate(saved):
            image_id = database.create_image(
                conn,
                job_id=job_id,
                ordinal=ordinal,
                source=source,
                raw_path=str(raw_path),
            )
            image_records.append((image_id, raw_path))

    background_tasks.add_task(
        run_job,
        job_id=job_id,
        image_records=image_records,
        db_path=db_path,
        processed_dir=processed_dir / job_id,
        analyze=analyzer,
    )

    log.info(
        "job %s accepted: %d image(s), %d rejected, rubric %s",
        job_id, len(image_records), len(rejected), opts.rubric_id,
    )
    return JobAccepted.for_job(UUID(job_id), InputType.UPLOAD, created_at, rejected=rejected)


@router.delete("/jobs/{job_id}/files", status_code=204, summary="Discard finished job image files")
def discard_job_files(job_id: str, request: Request) -> Response:
    """Discard image files when enabled, retaining results, scores and feedback."""
    if not request.app.state.settings.enable_job_file_cleanup:
        raise HTTPException(status_code=403, detail="Job file cleanup is disabled")
    try:
        UUID(job_id)
    except ValueError:
        raise HTTPException(status_code=404, detail="Unknown job") from None
    try:
        with database.get_conn(request.app.state.db_path) as conn:
            clean_job_files(
                conn, job_id=job_id, upload_dir=request.app.state.upload_dir,
                processed_dir=request.app.state.processed_dir,
            )
    except JobNotFound:
        raise HTTPException(status_code=404, detail="Unknown job") from None
    except JobStillRunning:
        raise HTTPException(status_code=409, detail="Job is still running") from None
    except (OSError, UnsafeJobStorage):
        log.exception("Could not discard files for job %s", job_id)
        raise HTTPException(status_code=500, detail="Could not discard job files") from None
    return Response(status_code=204)


@router.get(
    "/jobs/{job_id}",
    response_model=JobStatus,
    summary="Poll job status and progress",
)
def get_job_status(job_id: str, request: Request) -> JobStatus:
    db_path: Path = request.app.state.db_path

    try:
        UUID(job_id)
    except ValueError:
        raise HTTPException(
            status_code=404,
            detail=_error(ErrorCode.NOT_FOUND, f"Job {job_id!r} not found."),
        )

    with database.get_conn(db_path) as conn:
        row = database.query_job_progress(conn, job_id)

    if row is None:
        raise HTTPException(
            status_code=404,
            detail=_error(ErrorCode.NOT_FOUND, f"Job {job_id!r} not found."),
        )

    error: ErrorBody | None = None
    if row["status"] == JobState.FAILED:
        code_str = row["error_code"]
        try:
            code = ErrorCode(code_str)
        except ValueError:
            code = ErrorCode.INTERNAL_ERROR
        error = ErrorBody(
            code=code,
            message=row["error_message"] or "Job failed.",
        )

    return JobStatus(
        job_id=UUID(job_id),
        status=JobState(row["status"]),
        progress=JobProgress(
            images_total=row["images_total"] or 0,
            images_done=row["images_done"] or 0,
            images_failed=row["images_failed"] or 0,
        ),
        created_at=datetime.fromisoformat(row["created_at"]),
        updated_at=datetime.fromisoformat(row["updated_at"]),
        error=error,
    )


@router.get(
    "/jobs/{job_id}/results",
    response_model=JobResults,
    summary="Get stored results for a finished job",
    responses={
        404: {"description": "Unknown job_id"},
        409: {"description": "Job has not finished yet (JOB_NOT_FINISHED)"},
    },
)
def get_job_results(job_id: str, request: Request) -> JobResults:
    db_path: Path = request.app.state.db_path

    try:
        UUID(job_id)
    except ValueError:
        raise HTTPException(
            status_code=404,
            detail=_error(ErrorCode.NOT_FOUND, f"Job {job_id!r} not found."),
        )

    with database.get_conn(db_path) as conn:
        job = database.get_job(conn, job_id)
        if job is None:
            raise HTTPException(
                status_code=404,
                detail=_error(ErrorCode.NOT_FOUND, f"Job {job_id!r} not found."),
            )
        if not JobState(job["status"]).is_terminal:
            raise HTTPException(
                status_code=409,
                detail=_error(
                    ErrorCode.JOB_NOT_FINISHED,
                    f"Job {job_id!r} is still {job['status']}; results are not ready.",
                ),
            )
        results = build_job_results(conn, job_id)

    assert results is not None  # the job row was just read in the same transaction
    return results


@router.get(
    "/jobs/{job_id}/export",
    summary="Download a finished job's results as a file",
    response_class=Response,
    responses={
        200: {"content": {"text/csv": {}}, "description": "CSV file, one row per image and criterion"},
        404: {"description": "Unknown job_id"},
        409: {"description": "Job has not finished yet (JOB_NOT_FINISHED)"},
        422: {"description": "Unsupported export format"},
    },
)
def export_job_results(job_id: str, request: Request, format: str = "csv") -> Response:
    """Same data as ``/results``: image ids, criterion scores and explanations, feedback."""
    if format != "csv":
        raise HTTPException(
            status_code=422,
            detail=_error(ErrorCode.VALIDATION_ERROR, "Unsupported export format. Use format=csv."),
        )
    # Reuse the results endpoint so the export can never disagree with the dashboard
    # (and gets the same 404 for a bad id and 409 while the job is still running).
    results = get_job_results(job_id, request)
    filename = f"brandlens-results-{job_id[:8]}.csv"
    return Response(
        content=results_to_csv(results),
        media_type="text/csv; charset=utf-8",
        headers={
            "Content-Disposition": f'attachment; filename="{filename}"',
            "Cache-Control": "no-store",
            "X-Content-Type-Options": "nosniff",
        },
    )
