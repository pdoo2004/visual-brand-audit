"""CSV export of a finished job's results (SCRUM-164 / task 7.12).

``results_to_csv`` turns the same ``JobResults`` the dashboard shows into a flat file a
reviewer can open in Excel or Sheets. One row per image and criterion ("long" format),
so every score and explanation is a single cell. An image with no criteria (filtered
out or failed) still gets one row, so nothing the dashboard lists goes missing.

The text in some columns comes from outside the system (image URLs, file names, model
explanations). A spreadsheet treats a cell that starts with ``=``, ``+``, ``-`` or ``@``
as a formula, so those cells are prefixed with an apostrophe (CSV injection guard).
"""

from __future__ import annotations

import csv
import io
from collections.abc import Iterator

from brandlens.api.schemas import CriterionResult, ImageResult, JobResults

COLUMNS = (
    "job_id",
    "rubric_id",
    "image_id",
    "source",
    "image_status",
    "overall_score",
    "flagged",
    "reject_reason",
    "error_code",
    "error_message",
    "criterion_id",
    "criterion_source",
    "criterion_score",
    "criterion_weight",
    "criterion_availability",
    "criterion_label",
    "criterion_explanation",
    "criterion_evidence",
    "reviewer_verdict",
    "reviewer_feedback_criterion",
    "reviewer_comment",
)

_FORMULA_STARTS = ("=", "+", "-", "@", "\t", "\r")


def safe_cell(value: object) -> str:
    """Text for one CSV cell: blank for None, and never something a spreadsheet runs."""
    if value is None:
        return ""
    text = str(value)
    if text.startswith(_FORMULA_STARTS):
        return "'" + text
    return text


def _number(value: float | None) -> str:
    return "" if value is None else f"{value:g}"


def _rows(results: JobResults) -> Iterator[list[str]]:
    for image in results.images:
        criteria: list[CriterionResult | None] = list(image.criteria) or [None]
        for criterion in criteria:
            yield _row(results, image, criterion)


def _row(results: JobResults, image: ImageResult, criterion: CriterionResult | None) -> list[str]:
    feedback = image.feedback
    cells: list[object] = [
        results.job_id,
        results.rubric_id,
        image.image_id,
        image.source,
        image.status.value,
        _number(image.overall_score),
        "yes" if image.flagged else "no",
        image.reject_reason.value if image.reject_reason else None,
        image.error_code,
        image.error_message,
    ]
    if criterion is None:
        cells += [None] * 8
    else:
        cells += [
            criterion.criterion_id,
            criterion.source.value,
            _number(criterion.score),
            _number(criterion.weight),
            criterion.availability.value,
            criterion.label,
            criterion.explanation,
            " | ".join(criterion.evidence),
        ]
    if feedback is None:
        cells += [None] * 3
    else:
        cells += [feedback.verdict.value, feedback.criterion_id, feedback.comment]
    return [safe_cell(c) for c in cells]


def results_to_csv(results: JobResults) -> bytes:
    """The whole export as UTF-8 bytes with a BOM, so Excel shows accents correctly."""
    buffer = io.StringIO(newline="")
    writer = csv.writer(buffer, lineterminator="\r\n")
    writer.writerow(COLUMNS)
    writer.writerows(_rows(results))
    return buffer.getvalue().encode("utf-8-sig")
