"""Shared numeric validation and score results without import cycles."""

from __future__ import annotations

import math
from dataclasses import dataclass
from numbers import Real
from operator import ge, le
from typing import Any, Literal, TypeAlias

_OK = "ok"
_REVIEW = "unavailable_needs_review"
_PASS_FAIL = "pass_fail_thresholds"


@dataclass(frozen=True)
class RuleOutcome:
    """Score for one criterion, or the reason it could not be scored."""

    score: float | None
    availability: str
    rule_id: str
    reasons: tuple[str, ...]
    evidence: tuple[str, ...]
    label: str | None = None


ScoreDecision: TypeAlias = (
    bool | int | float | str | None | tuple[bool | int | float, str] | RuleOutcome
)


def score_result(
    value: bool | float,
    *,
    evidence: str | tuple[str, ...] = (),
    reasons: tuple[str, ...] = (),
) -> RuleOutcome:
    """Convert a CV decision with optional evidence and failure reasons."""
    # NumPy scalar comparisons often return numpy.bool_ or numpy.float32.
    # Convert scalar-like values without importing NumPy into the scorer.
    if not isinstance(value, (bool, Real)):
        scalar = getattr(value, "item", None)
        if callable(scalar):
            try:
                value = scalar()
            except (TypeError, ValueError):
                pass
    if not isinstance(value, (bool, Real)):
        raise TypeError("A scoring result must be a boolean or a numeric score.")
    evidence = (evidence,) if isinstance(evidence, str) else tuple(evidence)
    if isinstance(value, bool):
        score = 100.0 if value else 0.0
        reasons = () if value else reasons or evidence
        return RuleOutcome(score, _OK, _PASS_FAIL, reasons, evidence)
    return RuleOutcome(_direct_score(value), _OK, "direct_score", (), evidence)


def _threshold_check(
    measurement: str,
    value: float,
    relation: Literal[">=", "<="],
    threshold: str,
    bound: float,
) -> tuple[bool, str]:
    """Compare finite inputs and format evidence for the technical details."""
    compare = ge if relation == ">=" else le
    passed = compare(value, bound)
    actual, target = f"{value:.6g}", f"{bound:.6g}"
    if compare(float(actual), float(target)) != passed:
        actual, target = repr(value), repr(bound)
    return passed, f"{measurement} {actual} {relation} {threshold} {target}"


def _score_thresholds(
    measurements: dict[str, Any],
    params: dict[str, Any],
    bounds: tuple[tuple[str, Literal[">=", "<="], str], ...],
) -> RuleOutcome:
    """Score a criterion that requires every validated threshold to hold."""
    evidence: list[str] = []
    failures: list[str] = []
    for measurement, relation, threshold in bounds:
        passed, detail = _threshold_check(
            measurement, measurements[measurement], relation, threshold, params[threshold]
        )
        evidence.append(detail)
        if not passed:
            failures.append(detail)
    return score_result(not failures, evidence=tuple(evidence), reasons=tuple(failures))


def _direct_score(value: Any) -> float:
    """Validate and normalize an already numeric score."""
    message = "A direct score must be a finite number between 0 and 100."
    if isinstance(value, bool) or not isinstance(value, Real):
        raise TypeError(message)
    try:
        score = float(value)
    except (OverflowError, ValueError) as exc:
        raise ValueError(message) from exc
    if not math.isfinite(score) or not 0 <= score <= 100:
        raise ValueError(message)
    return score


def unavailable(rule_id: str, *reasons: str) -> RuleOutcome:
    """Build a review result. A reason is required so the gap stays visible."""
    text = reasons or ("Scoring inputs were incomplete.",)
    return RuleOutcome(None, _REVIEW, rule_id, text, ())


def _as_float(value: Any) -> float | None:
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        return None
    try:
        number = float(value)
    except (OverflowError, ValueError):
        return None
    if not math.isfinite(number):
        return None
    return number
