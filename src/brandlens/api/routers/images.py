"""Serve an image back to the results UI.

GET /api/v1/images/{image_id}/file  →  200 the original uploaded image
"""

from __future__ import annotations

from pathlib import Path
from uuid import UUID

from fastapi import APIRouter, HTTPException, Request
from fastapi.responses import Response

from brandlens.api import db as database
from brandlens.api.routers.jobs import _error
from brandlens.api.schemas import ErrorCode

router = APIRouter(prefix="/api/v1", tags=["images"])


def _media_type(head: bytes) -> str | None:
    """Content type judged by the file's own bytes, never by its name."""
    if head.startswith(b"\xff\xd8\xff"):
        return "image/jpeg"
    if head.startswith(b"\x89PNG\r\n\x1a\n"):
        return "image/png"
    if head[:4] == b"RIFF" and head[8:12] == b"WEBP":
        return "image/webp"
    return None


@router.get(
    "/images/{image_id}/file",
    response_class=Response,
    summary="Get the original uploaded image",
    responses={404: {"description": "Unknown image_id, or the file is no longer on disk"}},
)
def get_image_file(image_id: str, request: Request) -> Response:
    db_path: Path = request.app.state.db_path
    upload_root = Path(request.app.state.upload_dir).resolve()
    not_found = HTTPException(
        status_code=404,
        detail=_error(ErrorCode.NOT_FOUND, f"Image {image_id!r} not found."),
    )
    try:
        UUID(image_id)
    except ValueError:
        raise not_found from None

    with database.get_conn(db_path) as conn:
        raw_path = database.get_image_raw_path(conn, image_id)

    # The path comes from our own database (written at upload time), not from the request.
    # As a second safeguard, only serve files that live inside the upload directory.
    if not raw_path:
        raise not_found
    path = Path(raw_path).resolve()
    if not path.is_relative_to(upload_root) or not path.is_file():
        raise not_found
    # Read the size-limited image once so cleanup cannot remove it between
    # checking its type and handing the path to a deferred response.
    try:
        with path.open("rb") as handle:
            head = handle.read(16)
            media_type = _media_type(head)
            if media_type is None:
                raise not_found
            image = head + handle.read()
    except FileNotFoundError:
        raise not_found from None
    return Response(
        image,
        media_type=media_type,
        headers={"Cache-Control": "no-store", "X-Content-Type-Options": "nosniff"},
    )
