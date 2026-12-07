"""Browse rubrics and optionally save a new, uniquely named local rubric."""

from __future__ import annotations

import json
import logging
import os
import re
import uuid
from datetime import UTC, datetime
from pathlib import Path

from fastapi import APIRouter, HTTPException, Request
from pydantic import BaseModel, Field

from brandlens.config import ConfigurationError, load_cv_config

log = logging.getLogger(__name__)
router = APIRouter(prefix="/api/v1", tags=["configuration"])


def _configuration_directory(rubric_path: Path) -> Path:
    active = rubric_path.resolve()
    default = Path("config").resolve()
    return default if active.is_relative_to(default) else active.parent


def _read_document(path: Path) -> dict:
    with path.open(encoding="utf-8") as stream:
        document = json.load(stream)
    if not isinstance(document, dict):
        raise TypeError("configuration must be a JSON object")
    return document


def _available_configurations(directory: Path) -> dict[str, dict]:
    files = {}
    for path in sorted(directory.glob("*.json")):
        if not path.is_file() or not path.resolve().is_relative_to(directory):
            continue
        try:
            document = _read_document(path)
        except (OSError, TypeError, ValueError):
            continue
        if document.get("schema_version") == "1.1.0" and isinstance(document.get("criteria"), list):
            files[path.relative_to(directory).as_posix()] = document
    return files


def read_catalog_configuration(rubric_path: Path, filename: str) -> dict:
    document = _available_configurations(_configuration_directory(rubric_path)).get(filename)
    if document is None:
        raise HTTPException(status_code=404, detail={"message": "Configuration file not found."})
    return document


@router.get("/configuration/files")
def list_configurations(request: Request) -> dict:
    active: Path = request.app.state.rubric_path.resolve()
    directory = _configuration_directory(active)
    files = _available_configurations(directory)
    active_filename = active.relative_to(directory).as_posix()
    names = {
        filename: document["name"]
        for filename, document in files.items()
        if isinstance(document.get("name"), str)
    }
    if active_filename not in names:
        try:
            name = _read_document(active).get("name")
        except (OSError, TypeError, ValueError):
            name = None
        if isinstance(name, str):
            names[active_filename] = name
    return {
        "active": active_filename,
        "files": list(files),
        "names": names,
        "analyzer": request.app.state.settings.analyzer,
    }


@router.get("/configuration", response_model=dict)
def get_configuration(request: Request, filename: str | None = None) -> dict:
    """Read the active rubric or a file from the configuration catalog."""
    path: Path = request.app.state.rubric_path
    if filename is not None:
        return read_catalog_configuration(path, filename)
    try:
        return _read_document(path)
    except (OSError, TypeError, ValueError) as exc:
        log.warning("Unable to read configuration %s: %s", path, exc)
        raise HTTPException(
            status_code=500,
            detail={"code": "INTERNAL_ERROR", "message": "Brand configuration is unavailable."},
        ) from exc


class SaveConfigurationRequest(BaseModel):
    filename: str = Field(min_length=1, max_length=100)
    configuration: dict


@router.post("/configuration/saved", status_code=201)
def save_configuration(body: SaveConfigurationRequest, request: Request) -> dict:
    """Opt-in local-only operation; create a NEW JSON file, never overwrite."""
    if os.getenv("BRANDLENS_ENABLE_CONFIG_SAVE") != "1":
        raise HTTPException(
            status_code=403,
            detail={"message": "Server-side configuration saving is disabled. Set BRANDLENS_ENABLE_CONFIG_SAVE=1 only for trusted local development."},
        )
    rubric_path: Path = request.app.state.rubric_path
    try:
        load_cv_config(body.configuration)
        contents = json.dumps(body.configuration, indent=2, ensure_ascii=False, allow_nan=False) + "\n"
    except (ConfigurationError, TypeError, ValueError) as exc:
        raise HTTPException(status_code=422, detail={"message": str(exc)}) from exc
    if len(contents.encode("utf-8")) > 100_000:
        raise HTTPException(status_code=413, detail={"message": "Configuration exceeds 100 KB."})

    slug = re.sub(r"[^a-z0-9_-]+", "-", body.filename.lower()).strip("-_ ")[:48] or "custom"
    directory = _configuration_directory(rubric_path)
    stamp = datetime.now(UTC).strftime("%Y%m%dT%H%M%S")
    # Exclusive creation ensures even concurrent saves never overwrite a file.
    for _ in range(5):
        name = f"brand_standards_{slug}_{stamp}_{uuid.uuid4().hex[:12]}.json"
        try:
            with (directory / name).open("x", encoding="utf-8") as stream:
                stream.write(contents)
            return {"filename": name}
        except FileExistsError:
            continue
        except OSError as exc:
            log.exception("Could not save new configuration to %s", directory)
            raise HTTPException(status_code=500, detail={"message": "Unable to save configuration."}) from exc
    raise HTTPException(status_code=409, detail={"message": "Could not allocate a unique configuration name."})
