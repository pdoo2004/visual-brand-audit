"""Apply a rubric's rules and weights to CV measurements and model judgments.

``score_image`` scores only the selected criteria. A criterion with missing
inputs, an analyzer status of ``unavailable_needs_review``, or a null threshold
the rule needs stays unavailable and does not block the others.

Weights come from the rubric. Null weights on every selected criterion mean
equal weight. Applied weights are renormalized over the criteria that scored,
and unavailable criteria get applied weight 0. The overall score is the
weighted mean of the available scores. Image status is ``scored`` when every
selected criterion scored, ``partial`` when only some did, and ``failed`` when
none did. ``flagged`` is true when ``flag_threshold`` is set and the overall
score is below it.
"""

from __future__ import annotations

import math
from collections.abc import Mapping, Sequence
from dataclasses import dataclass, replace
from inspect import getattr_static
from typing import Any

from brandlens.scoring_common import (
    _OK,
    _PASS_FAIL,
    _REVIEW,
    RuleOutcome,
    _direct_score,
    score_result,
    unavailable,
)
from brandlens.vlm.scoring import _TONE_MAP, score_tone

_VLM_ALIASES = {
    "tone_approachability": ("tone_approachability", "B1"),
}


@dataclass(frozen=True)
class CriterionScore:
    """One criterion after rubric rules and weight renormalization."""

    criterion_id: str
    score: float | None
    weight: float
    configured_weight: float
    source: str
    label: str | None
    evidence: tuple[str, ...]
    availability: str
    rule_id: str
    reasons: tuple[str, ...]


@dataclass(frozen=True)
class ImageScore:
    """Criterion rows plus the weighted image summary."""

    rubric_id: str | None
    criteria: tuple[CriterionScore, ...]
    overall_score: float | None
    flagged: bool
    status: str


@dataclass(frozen=True)
class _Spec:
    criterion_id: str
    method: str
    weight: float | None
    params: dict[str, Any]
    required_measurements: tuple[str, ...]
    implementation_id: str | None
    settings: dict[str, Any] | None


def score_image(
    rubric: Mapping[str, Any],
    *,
    cv_results: Mapping[str, Any] | None = None,
    vlm_results: Mapping[str, Any] | None = None,
    criterion_ids: Sequence[str] | None = None,
    cv_criteria: Mapping[str, Any] | None = None,
) -> ImageScore:
    """Score one image from analyzer envelopes and model judgments.

    ``cv_results`` is keyed by criterion id. Values are analyzer envelopes
    (``status``, ``measurements``, ``reasons``) or a bare measurements dict.
    ``vlm_results`` is keyed by criterion id, or by ``B1`` for
    ``tone_approachability``. A value is a mapping or object with
    ``fit_score``, ``label`` or ``tone_label``, and ``evidence``.
    ``cv_criteria`` optionally maps criterion ids to the configured CV objects.
    Their ``score`` methods evaluate the corresponding measurements. A method
    may return a boolean, a 0–100 number, a review message, or None. A
    ``(result, explanation)`` tuple supplies optional evidence; a detailed
    ``RuleOutcome`` is still accepted for compatibility.
    A supplied object must match the criterion id and any explicit implementation
    id. When no object is supplied, the engine looks up the rubric's implementation
    in the CV registry. An unresolved scorer needs review. Legacy rubrics that omit
    ``implementation_id`` can use the single registered scorer for the criterion.

    Raises:
        TypeError: ``rubric`` is not a mapping or a CV scoring method returns
            an unsupported type.
        ValueError: the rubric or selection is invalid, a supplied CV object
            does not match the rubric, or a CV scoring method returns an
            out-of-range score or inconsistent availability.
    """
    specs = _select(_parse_rubric(rubric), criterion_ids)
    cv = dict(cv_results or {})
    vlm = dict(vlm_results or {})
    criteria_by_id = dict(cv_criteria or {})
    # Availability is known after scoring. Keep both the configured and applied
    # weights so results can show how review cases affected the weighting.
    outcomes = [_score_spec(spec, cv, vlm, criteria_by_id) for spec in specs]
    shares = _configured_shares(specs)
    applied = _applied_weights(specs, outcomes, shares)

    # Keep a result row for each selected criterion so review cases remain visible.
    criteria = tuple(
        CriterionScore(
            criterion_id=spec.criterion_id,
            score=outcome.score,
            weight=applied[spec.criterion_id],
            configured_weight=shares[spec.criterion_id],
            source=spec.method,
            label=outcome.label,
            evidence=outcome.evidence,
            availability=outcome.availability,
            rule_id=outcome.rule_id,
            reasons=outcome.reasons,
        )
        for spec, outcome in zip(specs, outcomes, strict=True)
    )
    overall = _overall(criteria)
    status = _status(criteria)
    return ImageScore(
        rubric_id=_rubric_id(rubric),
        criteria=criteria,
        overall_score=overall,
        flagged=_flagged(rubric, overall),
        status=status,
    )


def _parse_rubric(rubric: Mapping[str, Any]) -> list[_Spec]:
    if not isinstance(rubric, Mapping):
        raise TypeError("rubric must be a mapping.")
    raw_criteria = rubric.get("criteria")
    if not isinstance(raw_criteria, list) or not raw_criteria:
        raise ValueError("rubric criteria must be a non-empty list.")
    specs: list[_Spec] = []
    seen: set[str] = set()
    for raw in raw_criteria:
        if not isinstance(raw, Mapping):
            raise TypeError("each criterion must be an object.")
        criterion_id = raw.get("criterion_id")
        if not isinstance(criterion_id, str) or not criterion_id:
            raise ValueError("each criterion needs a criterion_id.")
        if criterion_id in seen:
            raise ValueError(f"duplicate criterion_id: {criterion_id}")
        seen.add(criterion_id)
        method = raw.get("method")
        if method not in ("cv", "vlm"):
            raise ValueError(f"{criterion_id} method must be 'cv' or 'vlm'.")
        weight = _weight(criterion_id, raw.get("weight"))
        params = raw.get("params") or {}
        if not isinstance(params, Mapping):
            raise TypeError(f"{criterion_id} params must be an object.")
        required = raw.get("required_measurements") or []
        if not isinstance(required, list) or not all(isinstance(item, str) for item in required):
            raise TypeError(f"{criterion_id} required_measurements must be a list of strings.")
        implementation_id = None
        if method == "cv" and "implementation_id" in raw:
            implementation_id = raw["implementation_id"]
            if not isinstance(implementation_id, str) or not implementation_id.strip():
                raise ValueError(f"{criterion_id} implementation_id must be a nonempty string.")
        settings = raw.get("settings")
        specs.append(
            _Spec(
                criterion_id=criterion_id,
                method=method,
                weight=weight,
                params=dict(params),
                required_measurements=tuple(required),
                implementation_id=implementation_id,
                settings=dict(settings) if isinstance(settings, Mapping) else None,
            )
        )
    return specs


def _weight(criterion_id: str, value: Any) -> float | None:
    if value is None:
        return None
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        raise TypeError(f"{criterion_id} weight must be a number or null.")
    if not math.isfinite(value) or not 0 <= value <= 1:
        raise ValueError(f"{criterion_id} weight must be from 0 to 1.")
    return float(value)


def _select(specs: list[_Spec], criterion_ids: Sequence[str] | None) -> list[_Spec]:
    by_id = {spec.criterion_id: spec for spec in specs}
    if criterion_ids is None:
        return specs
    if not criterion_ids:
        raise ValueError("criterion_ids must list at least one criterion.")
    unknown = [criterion_id for criterion_id in criterion_ids if criterion_id not in by_id]
    if unknown:
        raise ValueError("Unknown criterion ids: " + ", ".join(unknown))
    if len(set(criterion_ids)) != len(criterion_ids):
        raise ValueError("criterion_ids must not repeat a criterion.")
    # Preserve the caller's order in the result rows.
    return [by_id[criterion_id] for criterion_id in criterion_ids]


def _score_spec(
    spec: _Spec,
    cv_results: Mapping[str, Any],
    vlm_results: Mapping[str, Any],
    cv_criteria: Mapping[str, Any],
) -> RuleOutcome:
    if spec.method == "cv":
        return _score_cv(
            spec, cv_results.get(spec.criterion_id), cv_criteria.get(spec.criterion_id)
        )
    return _score_vlm(spec, _lookup_vlm(vlm_results, spec.criterion_id))


def _score_cv(spec: _Spec, raw: Any, criterion: Any = None) -> RuleOutcome:
    if criterion is not None:
        # Different implementations can share a criterion ID. Check both IDs
        # to keep the scorer tied to the rubric's implementation choice.
        configured_id = getattr(criterion, "criterion_id", spec.criterion_id)
        if configured_id != spec.criterion_id:
            raise ValueError(
                f"CV criterion {configured_id!r} does not match {spec.criterion_id!r}."
            )
        if spec.implementation_id is not None:
            configured_implementation = getattr(criterion, "implementation_id", None)
            if configured_implementation != spec.implementation_id:
                raise ValueError(
                    f"CV implementation {configured_implementation!r} does not match "
                    f"{spec.implementation_id!r} for {spec.criterion_id}."
                )
    if raw is None:
        return unavailable(_PASS_FAIL, f"No CV result for {spec.criterion_id}.")
    status, measurements, reasons = _parse_cv(raw)
    # Preserve the analyzer's review reason before checking individual measurements.
    if status == _REVIEW:
        return unavailable(
            _PASS_FAIL, *(reasons or (f"{spec.criterion_id} measurement is unavailable.",))
        )
    if status != "available":
        return unavailable(_PASS_FAIL, f"Unknown measurement status: {status}.")
    missing = _missing(measurements, spec.required_measurements)
    if missing:
        return unavailable(_PASS_FAIL, "Missing measurements: " + ", ".join(missing) + ".")
    scorer = getattr(criterion, "score", None)
    if callable(scorer):
        outcome = scorer(measurements, spec.params)
        if outcome is not NotImplemented:
            return _cv_outcome(spec, outcome)
    # A measurement-only implementation can defer scoring to the registry.
    scorer = _registered_cv_scorer(spec)
    if scorer is not None:
        outcome = scorer(measurements, spec.params)
        if outcome is not NotImplemented:
            return _cv_outcome(spec, outcome)
    identifier = spec.criterion_id
    if spec.implementation_id is not None:
        identifier = f"{identifier} (implementation_id {spec.implementation_id!r})"
    return unavailable("unsupported_criterion", f"No scoring rule is registered for {identifier}.")


def _cv_outcome(spec: _Spec, value: Any) -> RuleOutcome:
    """Convert a CV decision or review message to the shared result format."""
    if isinstance(value, RuleOutcome):
        # Detailed returns go through the same score range checks before weighting.
        if value.availability == _OK:
            return replace(value, score=_direct_score(value.score))
        if value.availability == _REVIEW and value.score is None:
            return value
        raise ValueError(
            f"{spec.criterion_id} score() returned an invalid RuleOutcome. "
            "An unavailable result must use 'unavailable_needs_review' and a null score."
        )
    if value is None or isinstance(value, str):
        reason = (value or "").strip() or f"{spec.criterion_id} score is unavailable."
        return unavailable(_PASS_FAIL, reason)
    evidence = ()
    if isinstance(value, tuple):
        if len(value) != 2 or not isinstance(value[1], str) or not value[1].strip():
            raise TypeError("A score with an explanation must be (score, nonempty string).")
        value, evidence = value
    try:
        return score_result(value, evidence=evidence)
    except TypeError as exc:
        raise TypeError(
            f"{spec.criterion_id} score() must return a bool, a 0–100 number, "
            "a review string, None, or a (score, explanation) tuple."
        ) from exc


def _registered_cv_scorer(spec: _Spec):
    """Resolve an explicit implementation or an unambiguous legacy scorer."""
    # Lazy import prevents the VLM-only path from loading CV image dependencies.
    from brandlens.cv.criterion_base import CriterionBase
    from brandlens.cv.registry import CV_REGISTRY

    # An explicit implementation ID selects a specific entry. A legacy rubric
    # can resolve by criterion ID when it identifies one scoring implementation.
    base_score = getattr_static(CriterionBase, "score")
    matches = [
        cls for implementation_id, cls in CV_REGISTRY.items()
        if (spec.implementation_id is None or implementation_id == spec.implementation_id)
        and cls.criterion_id == spec.criterion_id
        and getattr(cls, "implementation_id", None) == implementation_id
        and getattr_static(cls, "score", None) not in (None, base_score)
    ]
    if len(matches) != 1:
        return None
    selected = matches[0]
    descriptor = getattr_static(selected, "score")
    if isinstance(descriptor, (staticmethod, classmethod)):
        return selected.score
    # Instance methods may use measurement settings. The pipeline normally
    # passes an already-constructed object; this supports direct scorer calls.
    return getattr(selected(spec.settings or {}), "score", None)


def _score_vlm(spec: _Spec, raw: Any) -> RuleOutcome:
    mapping = spec.params.get("score_mapping")
    named = mapping if isinstance(mapping, str) else _TONE_MAP
    if raw is None:
        return unavailable(named, f"No model result for {spec.criterion_id}.")
    if isinstance(raw, Mapping) and raw.get("ok") is False:
        errors = raw.get("errors") or (f"{spec.criterion_id} model output was rejected.",)
        return unavailable(named, *(str(error) for error in errors))
    measurements = _vlm_measurements(raw)
    if measurements is None:
        return unavailable(named, f"Model result for {spec.criterion_id} could not be read.")
    missing = _missing(measurements, spec.required_measurements)
    if missing:
        return unavailable(named, "Missing measurements: " + ", ".join(missing) + ".")
    return score_tone(measurements, spec.params)


def _parse_cv(raw: Any) -> tuple[str, dict[str, Any], tuple[str, ...]]:
    if not isinstance(raw, Mapping):
        return _REVIEW, {}, ("CV result is not an object.",)
    # The pipeline sends envelopes. Direct callers can supply measurements alone.
    if "measurements" in raw or "status" in raw:
        measurements = raw.get("measurements") or {}
        if not isinstance(measurements, Mapping):
            return _REVIEW, {}, ("measurements is not an object.",)
        reasons = raw.get("reasons") or ()
        if not isinstance(reasons, (list, tuple)):
            reasons = (str(reasons),)
        return str(raw.get("status") or "available"), dict(measurements), tuple(
            str(reason) for reason in reasons
        )
    return "available", dict(raw), ()


def _lookup_vlm(results: Mapping[str, Any], criterion_id: str) -> Any:
    for key in _VLM_ALIASES.get(criterion_id, (criterion_id,)):
        if key in results:
            return results[key]
    return None


def _vlm_measurements(raw: Any) -> dict[str, Any] | None:
    # Normalize both model response forms before checking the rubric's required fields.
    if isinstance(raw, Mapping):
        label = raw.get("label", raw.get("tone_label"))
        return {
            "label": label,
            "fit_score": raw.get("fit_score"),
            "evidence": raw.get("evidence"),
        }
    fit = getattr(raw, "fit_score", None)
    label = getattr(raw, "tone_label", None)
    if label is None:
        label = getattr(raw, "label", None)
    evidence = getattr(raw, "evidence", None)
    if fit is None and label is None and evidence is None:
        return None
    return {"label": label, "fit_score": fit, "evidence": evidence}


def _missing(measurements: Mapping[str, Any], required: tuple[str, ...]) -> list[str]:
    missing: list[str] = []
    for key in required:
        if _blank(measurements.get(key)):
            missing.append(key)
    return missing


def _blank(value: Any) -> bool:
    # Zero and False are supplied measurements. Each scorer checks their types.
    if value is None:
        return True
    if isinstance(value, str):
        return not value.strip()
    return isinstance(value, float) and not math.isfinite(value)


def _configured_shares(specs: Sequence[_Spec]) -> dict[str, float]:
    # Normalize weights over the selected criteria before accounting for review cases.
    weights = [spec.weight for spec in specs]
    if all(weight is None for weight in weights):
        share = 1.0 / len(specs)
        return {spec.criterion_id: share for spec in specs}
    if any(weight is None for weight in weights):
        raise ValueError(
            "Rubric weights must all be numbers or all be null. Null means equal weight."
        )
    total = sum(weight or 0.0 for weight in weights)
    if total <= 0:
        raise ValueError("Selected criteria need a positive total weight.")
    return {spec.criterion_id: float(spec.weight or 0.0) / total for spec in specs}


def _applied_weights(
    specs: Sequence[_Spec],
    outcomes: Sequence[RuleOutcome],
    shares: Mapping[str, float],
) -> dict[str, float]:
    available = [
        spec.criterion_id
        for spec, outcome in zip(specs, outcomes, strict=True)
        if outcome.availability == _OK
    ]
    available_share = sum(shares[criterion_id] for criterion_id in available)
    applied: dict[str, float] = {}
    if available and available_share <= 0:
        # If only zero-weight criteria scored, give those criteria equal shares.
        equal = 1.0 / len(available)
        available_set = set(available)
        for spec in specs:
            applied[spec.criterion_id] = equal if spec.criterion_id in available_set else 0.0
        return applied
    for spec, outcome in zip(specs, outcomes, strict=True):
        if outcome.availability == _OK and available_share > 0:
            applied[spec.criterion_id] = shares[spec.criterion_id] / available_share
        else:
            applied[spec.criterion_id] = 0.0
    return applied


def _overall(criteria: Sequence[CriterionScore]) -> float | None:
    scored = [row for row in criteria if row.availability == _OK and row.score is not None]
    if not scored:
        return None
    overall = sum(row.score * row.weight for row in scored if row.score is not None)
    # Floating-point weight normalization can put a perfect score just above the API limit.
    return min(overall, 100.0)


def _status(criteria: Sequence[CriterionScore]) -> str:
    # This status describes analysis coverage. The numeric score drives the flag.
    available = sum(1 for row in criteria if row.availability == _OK)
    if available == 0:
        return "failed"
    if available == len(criteria):
        return "scored"
    return "partial"


def _flagged(rubric: Mapping[str, Any], overall: float | None) -> bool:
    threshold = rubric.get("flag_threshold")
    if threshold is None or overall is None:
        return False
    if isinstance(threshold, bool) or not isinstance(threshold, (int, float)):
        raise TypeError("flag_threshold must be a number or null.")
    if not math.isfinite(threshold) or not 0 <= threshold <= 100:
        raise ValueError("flag_threshold must be from 0 to 100.")
    return overall < float(threshold)


def _rubric_id(rubric: Mapping[str, Any]) -> str | None:
    rubric_id = rubric.get("rubric_id")
    if rubric_id is None:
        return None
    if not isinstance(rubric_id, str):
        raise TypeError("rubric_id must be a string.")
    return rubric_id
