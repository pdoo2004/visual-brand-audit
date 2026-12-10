"""Shared numeric validation and score results without import cycles."""

from __future__ import annotations

import math
from dataclasses import dataclass
from numbers import Integral, Real
from operator import ge, index, le
from typing import Any, Literal, TypeAlias

_OK = "ok"
_REVIEW = "unavailable_needs_review"
_PASS_FAIL = "pass_fail_thresholds"

# Each bound names a measurement, an operator, and the rubric parameter to compare.
_Threshold: TypeAlias = tuple[str, Literal[">=", "<="], str]


@dataclass(frozen=True)
class RuleOutcome:
    """Score and evidence for one criterion, with reasons for failure or review."""

    score: float | None
    availability: str
    rule_id: str
    reasons: tuple[str, ...]
    evidence: tuple[str, ...]
    label: str | None = None


# A string or None requests review. A (score, explanation) tuple adds evidence.
ScoreDecision: TypeAlias = (
    bool | int | float | str | None | tuple[bool | int | float, str] | RuleOutcome
)


def score_result(
    value: bool | float,
    *,
    evidence: str | tuple[str, ...] = (),
    reasons: tuple[str, ...] = (),
) -> RuleOutcome:
    """Convert a CV decision with optional evidence and failure reasons.

    If a failure supplies only evidence, that text also serves as its reason.
    """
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
    # bool inherits from int. Check it first so True scores 100 and 1 scores 1.
    if isinstance(value, bool):
        score = 100.0 if value else 0.0
        reasons = () if value else reasons or evidence
        return RuleOutcome(score, _OK, _PASS_FAIL, reasons, evidence)
    return RuleOutcome(_direct_score(value), _OK, "direct_score", (), evidence)


def _python_number(value: Real) -> int | float:
    """Convert real scalars before comparing them and preserve integer precision."""
    if isinstance(value, Integral):
        return index(value)
    return float(value)


def _check_thresholds(
    measurements: dict[str, Any],
    params: dict[str, Any],
    bounds: tuple[_Threshold, ...],
) -> list[tuple[bool, str]]:
    """Return each comparison and its text for the Technical details panel.

    Framing uses the individual results to accept either center or thirds.
    """
    # An empty group would otherwise count as an all-pass result.
    if not bounds:
        raise ValueError("At least one threshold is required.")

    checks: list[tuple[_Threshold, bool, int | float, int | float]] = []
    precise_measurements: set[str] = set()
    for comparison in bounds:
        measurement, relation, threshold = comparison
        if relation == ">=":
            compare = ge
        elif relation == "<=":
            compare = le
        else:
            raise ValueError(f"Unsupported threshold operator {relation!r}.")
        value = _python_number(measurements[measurement])
        bound = _python_number(params[threshold])
        passed = compare(value, bound)
        checks.append((comparison, passed, value, bound))
        actual, target = f"{value:.6g}", f"{bound:.6g}"
        # Technical details uses one displayed value for both ends of a range.
        # If rounding hides a failed check, keep precision for all its bounds.
        if compare(float(actual), float(target)) != passed:
            precise_measurements.add(measurement)

    details: list[tuple[bool, str]] = []
    for (measurement, relation, threshold), passed, value, bound in checks:
        if measurement in precise_measurements:
            actual, target = repr(value), repr(bound)
        else:
            actual, target = f"{value:.6g}", f"{bound:.6g}"
        detail = f"{measurement} {actual} {relation} {threshold} {target}"
        details.append((passed, detail))
    return details


def _score_thresholds(
    measurements: dict[str, Any],
    params: dict[str, Any],
    bounds: tuple[_Threshold, ...],
) -> RuleOutcome:
    """Require every bound to pass and retain evidence for each comparison."""
    checks = _check_thresholds(measurements, params, bounds)
    evidence = tuple(detail for _, detail in checks)
    failures = tuple(detail for passed, detail in checks if not passed)
    return score_result(not failures, evidence=evidence, reasons=failures)


def _direct_score(value: Any) -> float:
    """Require a finite numeric score in the 0–100 range."""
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


def _as_number(value: Any) -> int | float | None:
    """Read a finite Python or NumPy real scalar for a measurement or bound."""
    if isinstance(value, bool) or not isinstance(value, Real):
        return None
    try:
        number = _python_number(value)
        return number if math.isfinite(number) else None
    except (OverflowError, TypeError, ValueError):
        return None


def _as_float(value: Any) -> float | None:
    """Read a finite real scalar as a Python float."""
    number = _as_number(value)
    return float(number) if number is not None else None
