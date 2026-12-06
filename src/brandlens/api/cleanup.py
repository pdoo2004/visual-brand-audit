"""Terminal-job file cleanup. Never delete database results, scores, or feedback."""

from __future__ import annotations

import argparse
import logging
import shutil
import sqlite3
import stat
import sys
from datetime import UTC, datetime, timedelta
from pathlib import Path
from uuid import UUID

from brandlens.api import db as database
from brandlens.api.config import Settings

log = logging.getLogger(__name__)
TERMINAL = ("completed", "completed_with_errors", "failed")


class JobNotFound(ValueError):
    """Requested job does not exist."""


class JobStillRunning(ValueError):
    """Requested job is not terminal."""


class UnsafeJobStorage(ValueError):
    """The configured root or job path is unsafe to delete."""


def _is_storage_directory(path: Path) -> bool:
    try:
        info = path.lstat()
    except FileNotFoundError:
        return False
    attributes = getattr(info, "st_file_attributes", 0)
    if not stat.S_ISDIR(info.st_mode) or attributes & stat.FILE_ATTRIBUTE_REPARSE_POINT:
        raise UnsafeJobStorage(f"Unexpected job storage directory: {path}")
    return True


def _ignore_missing_file(_function, _path, error: BaseException) -> None:
    # Another cleanup can remove an entry after rmtree has listed it.
    if not isinstance(error, FileNotFoundError):
        raise error


def clean_job_files(
    conn: sqlite3.Connection,
    *,
    job_id: str,
    upload_dir: Path,
    processed_dir: Path,
) -> bool:
    """Remove terminal job's raw/processed directories and null DB paths.

    Returns True if at least one directory existed. A repeat call is harmless.
    Call inside `database.get_conn(...)` to commit the path changes.
    """
    UUID(job_id)
    job = database.get_job(conn, job_id)
    if job is None:
        raise JobNotFound(job_id)
    if job["status"] not in TERMINAL:
        raise JobStillRunning(job_id)

    # Validate both trees before deleting either one, including Windows junctions.
    targets = tuple(
        root / job_id
        for root in (upload_dir, processed_dir)
        if _is_storage_directory(root) and _is_storage_directory(root / job_id)
    )
    for target in dict.fromkeys(targets):
        if sys.version_info >= (3, 12):
            shutil.rmtree(target, onexc=_ignore_missing_file)
        else:
            shutil.rmtree(
                target, onerror=lambda func, path, info: _ignore_missing_file(func, path, info[1])
            )

    conn.execute(
        "UPDATE images SET raw_path = NULL, processed_path = NULL WHERE job_id = ?",
        (job_id,),
    )
    return bool(targets)


def clean_expired_jobs(
    *,
    db_path: Path,
    upload_dir: Path,
    processed_dir: Path,
    older_than_hours: float = 24,
) -> int:
    """Expire only finished jobs whose terminal status is older than cutoff."""
    if older_than_hours <= 0:
        raise ValueError("older_than_hours must be positive")
    cutoff = (datetime.now(UTC) - timedelta(hours=older_than_hours)).strftime(
        "%Y-%m-%dT%H:%M:%S.%f"
    )[:-3] + "Z"
    count = 0
    with database.get_conn(db_path) as conn:
        jobs = conn.execute(
            "SELECT job_id FROM jobs WHERE status IN (?, ?, ?) AND updated_at < ?",
            (*TERMINAL, cutoff),
        ).fetchall()
        for row in jobs:
            try:
                removed = clean_job_files(
                    conn,
                    job_id=row["job_id"],
                    upload_dir=upload_dir,
                    processed_dir=processed_dir,
                )
                count += int(removed)
            except (OSError, ValueError):
                log.exception("Could not clean expired job %s", row["job_id"])
    return count


def main() -> None:
    parser = argparse.ArgumentParser(description="Expire finished BrandLens job image files")
    parser.add_argument("--older-than-hours", type=float, default=24.0)
    args = parser.parse_args()
    settings = Settings.from_env()
    count = clean_expired_jobs(
        db_path=settings.db_path,
        upload_dir=settings.upload_dir,
        processed_dir=settings.processed_dir,
        older_than_hours=args.older_than_hours,
    )
    print(f"Cleaned files for {count} expired terminal jobs")


if __name__ == "__main__":
    main()
