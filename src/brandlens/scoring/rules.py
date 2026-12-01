"""Map one criterion's measurements to a score using that criterion's rubric params.

Rule ids are stored on each result so a score can be traced to the configuration:

* ``pass_fail_thresholds`` — exposure, contrast, color palette fit, framing, and sharpness.
  Score 100 when every active bound holds, otherwise 0. A null bound the
  rule still needs, or a missing measurement, is ``unavailable_needs_review``
  rather than a failing score.
* ``linear_1_5_to_0_100`` — tone, from ``params.score_mapping``.
  ``(fit_score - fit_score_min) / (fit_score_max - fit_score_min) * 100``.
"""

from __future__ import annotations

import math
from dataclasses import dataclass
from typing import Any

_OK = "ok"
_REVIEW = "unavailable_needs_review"
_PASS_FAIL = "pass_fail_thresholds"
_LEGACY_PALETTE_MAPPING = "linear_distance_to_0_100"
_TONE_MAP = "linear_1_5_to_0_100"


@dataclass(frozen=True)
class RuleOutcome:
    """Score for one criterion, or the reason it could not be scored."""

    score: float | None
    availability: str
    rule_id: str
    reasons: tuple[str, ...]
    evidence: tuple[str, ...]
    label: str | None = None


def unavailable(rule_id: str, *reasons: str) -> RuleOutcome:
    """Build a review result. A reason is required so the gap stays visible."""
    text = reasons or ("Scoring inputs were incomplete.",)
    return RuleOutcome(None, _REVIEW, rule_id, text, ())


def score_exposure(measurements: dict[str, Any], params: dict[str, Any]) -> RuleOutcome:
    """Pass only inside the luminance window and clipping caps."""
    return _pass_fail(
        measurements,
        params,
        (
            ("mean_luminance", "mean_luminance_min", "gte"),
            ("mean_luminance", "mean_luminance_max", "lte"),
            ("near_black_fraction", "near_black_fraction_max", "lte"),
            ("near_white_fraction", "near_white_fraction_max", "lte"),
        ),
    )


def score_contrast(measurements: dict[str, Any], params: dict[str, Any]) -> RuleOutcome:
    """Pass only inside the spread window. Flat and harsh both fail."""
    return _pass_fail(
        measurements,
        params,
        (
            ("luminance_std", "luminance_std_min", "gte"),
            ("luminance_std", "luminance_std_max", "lte"),
            ("p5_p95_range", "p5_p95_range_min", "gte"),
            ("p5_p95_range", "p5_p95_range_max", "lte"),
            ("near_black_fraction", "near_black_fraction_max", "lte"),
            ("near_white_fraction", "near_white_fraction_max", "lte"),
        ),
    )


def score_palette(measurements: dict[str, Any], params: dict[str, Any]) -> RuleOutcome:
    """Pass when palette distance is at or below the configured maximum."""
    named = params.get("score_mapping")
    # Accept rubrics saved with the previous mapping name.
    if named not in (None, _PASS_FAIL, _LEGACY_PALETTE_MAPPING):
        return unavailable(str(named), f"Unsupported score_mapping: {named}")
    maximum = _optional_bound(params, "palette_distance_max")
    if maximum is None:
        return unavailable(_PASS_FAIL, "Rubric threshold unset: palette_distance_max")
    if maximum <= 0:
        raise ValueError("palette_distance_max must be positive.")
    distance = _as_float(measurements.get("palette_distance"))
    if distance is None:
        return unavailable(_PASS_FAIL, "Missing measurement palette_distance.")
    if distance < 0:
        return unavailable(_PASS_FAIL, "palette_distance must be nonnegative.")
    if distance <= maximum:
        detail = f"palette_distance {_num(distance)} <= palette_distance_max {_num(maximum)}"
        return RuleOutcome(100.0, _OK, _PASS_FAIL, (), (detail,))
    detail = (
        f"palette_distance {_num(distance)} exceeds palette_distance_max {_num(maximum)}"
    )
    return RuleOutcome(0.0, _OK, _PASS_FAIL, (detail,), (detail,))


def score_framing(measurements: dict[str, Any], params: dict[str, Any]) -> RuleOutcome:
    """Pass when the subject is near center or a third, and inside any margin bound.

    Accepts legacy names (center_offset / thirds_offset) and the native CV names
    from brand_standards.json (center_distance / nearest_thirds_distance).
    """
    measurements = _framing_measurements(measurements)
    params = _framing_params(params)
    position_bounds = []
    for measurement, param in (
        ("center_offset", "center_offset_max"),
        ("thirds_offset", "thirds_offset_max"),
    ):
        bound = _optional_bound(params, param)
        if bound is not None:
            position_bounds.append((measurement, param, bound))
    if not position_bounds:
        return unavailable(
            _PASS_FAIL,
            "Rubric thresholds unset: center_offset_max/center_distance_max, "
            "thirds_offset_max/nearest_thirds_distance_max",
        )

    evidence: list[str] = []
    failures: list[str] = []
    position_pass = False
    for measurement, param, bound in position_bounds:
        actual = _as_float(measurements.get(measurement))
        if actual is None:
            return unavailable(_PASS_FAIL, f"Missing measurement {measurement}.")
        detail = f"{measurement} {_num(actual)} <= {param} {_num(bound)}"
        evidence.append(detail)
        position_pass = position_pass or actual <= bound
    if not position_pass:
        failures.append(
            "subject is outside every configured center and thirds bound"
        )

    margin = _optional_bound(params, "edge_margin_min")
    if margin is not None:
        actual = _as_float(measurements.get("edge_margin_min"))
        if actual is None:
            return unavailable(_PASS_FAIL, "Missing measurement edge_margin_min.")
        detail = f"edge_margin_min {_num(actual)} >= params.edge_margin_min {_num(margin)}"
        evidence.append(detail)
        if actual < margin:
            failures.append(detail)

    if failures:
        return RuleOutcome(0.0, _OK, _PASS_FAIL, tuple(failures), tuple(evidence))
    return RuleOutcome(100.0, _OK, _PASS_FAIL, (), tuple(evidence))


def score_sharpness(measurements: dict[str, Any], params: dict[str, Any]) -> RuleOutcome:
    """Pass subject sharpness and ratio bounds. Intentional motion is not an automatic fail.

    Accepts legacy names (subject_sharpness / sharpness_ratio) and native CV names
    (subject_laplacian_variance / detail_emphasis_index).
    """
    measurements = _sharpness_measurements(measurements)
    params = _sharpness_params(params)
    active = []
    unset = []
    for measurement, param in (
        ("subject_sharpness", "subject_sharpness_min"),
        ("sharpness_ratio", "sharpness_ratio_min"),
    ):
        bound = _optional_bound(params, param)
        if bound is None:
            unset.append(param)
        else:
            active.append((measurement, param, bound))
    if not active:
        return unavailable(_PASS_FAIL, "Rubric thresholds unset: " + ", ".join(unset))

    evidence: list[str] = []
    failures: list[str] = []
    for measurement, param, bound in active:
        actual = _as_float(measurements.get(measurement))
        if actual is None:
            return unavailable(_PASS_FAIL, f"Missing measurement {measurement}.")
        detail = f"{measurement} {_num(actual)} >= {param} {_num(bound)}"
        evidence.append(detail)
        if actual < bound:
            failures.append(detail)

    motion = measurements.get("intentional_motion")
    policy = params.get("intentional_motion_policy")
    if motion is True and failures:
        if policy != "needs_review_not_automatic_fail":
            return unavailable(
                _PASS_FAIL,
                "intentional_motion is true and intentional_motion_policy "
                f"is {policy!r}, which this scorer does not apply as a pass.",
            )
        return unavailable(
            _PASS_FAIL,
            "intentional_motion is true and policy is "
            "needs_review_not_automatic_fail, so a failing sharpness "
            "measurement is not scored as a fail",
        )
    if failures:
        return RuleOutcome(0.0, _OK, _PASS_FAIL, tuple(failures), tuple(evidence))
    return RuleOutcome(100.0, _OK, _PASS_FAIL, (), tuple(evidence))


def score_tone(measurements: dict[str, Any], params: dict[str, Any]) -> RuleOutcome:
    """Map an integer fit score with the rubric's named score_mapping."""
    mapping = params.get("score_mapping")
    if mapping is None:
        return unavailable(_TONE_MAP, "Rubric score_mapping unset.")
    if mapping != _TONE_MAP:
        return unavailable(str(mapping), f"Unsupported score_mapping: {mapping}")

    low = _integer_param(params, "fit_score_min", default=1)
    high = _integer_param(params, "fit_score_max", default=5)
    if high <= low:
        raise ValueError("fit_score_max must be greater than fit_score_min.")

    fit = measurements.get("fit_score")
    if isinstance(fit, bool) or not isinstance(fit, int):
        return unavailable(mapping, "fit_score must be an integer.")
    if not low <= fit <= high:
        return unavailable(mapping, f"fit_score {fit} is outside {low}..{high}.")

    raw_label = measurements.get("label")
    label = raw_label.strip() if isinstance(raw_label, str) else ""
    # Low fit may honestly name no target-tone words (empty tone_label).
    if not label:
        if fit > 2:
            return unavailable(mapping, "Missing measurement label.")
    else:
        allowed = params.get("allowed_labels")
        if isinstance(allowed, list):
            allowed_words = {str(word).strip().casefold() for word in allowed}
            words = [word.strip() for word in label.split(",") if word.strip()]
            rejected = [word for word in words if word.casefold() not in allowed_words]
            if not words or rejected:
                shown = ", ".join(rejected or ["(empty)"])
                return unavailable(mapping, f"label not in allowed_labels: {shown}")

    evidence = measurements.get("evidence")
    if not isinstance(evidence, str) or not evidence.strip():
        return unavailable(mapping, "Missing measurement evidence.")
    score = (fit - low) / (high - low) * 100.0
    trace = (
        f"fit_score {fit} mapped by {mapping} "
        f"from fit_score_min {low}..fit_score_max {high} -> {_num(score)}"
    )
    return RuleOutcome(score, _OK, mapping, (), (evidence.strip(), trace), label=label)


def _framing_params(params: dict[str, Any]) -> dict[str, Any]:
    """Map native rubric param names onto the legacy framing scorer keys."""
    out = dict(params)
    if "center_offset_max" not in out and "center_distance_max" in out:
        out["center_offset_max"] = out["center_distance_max"]
    if "thirds_offset_max" not in out and "nearest_thirds_distance_max" in out:
        out["thirds_offset_max"] = out["nearest_thirds_distance_max"]
    return out


def _framing_measurements(measurements: dict[str, Any]) -> dict[str, Any]:
    """Map native CV framing measurements onto legacy scorer keys."""
    out = dict(measurements)
    if "center_offset" not in out and "center_distance" in out:
        out["center_offset"] = out["center_distance"]
    if "thirds_offset" not in out and "nearest_thirds_distance" in out:
        out["thirds_offset"] = out["nearest_thirds_distance"]
    if "edge_margin_min" not in out:
        margins = [
            _as_float(out.get(name))
            for name in ("left_margin", "right_margin", "top_margin", "bottom_margin")
        ]
        present = [value for value in margins if value is not None]
        if present:
            out["edge_margin_min"] = min(present)
    return out


def _sharpness_params(params: dict[str, Any]) -> dict[str, Any]:
    """Map native rubric param names onto the legacy sharpness scorer keys."""
    out = dict(params)
    if "subject_sharpness_min" not in out and "subject_laplacian_variance_min" in out:
        out["subject_sharpness_min"] = out["subject_laplacian_variance_min"]
    if "sharpness_ratio_min" not in out and "detail_emphasis_index_min" in out:
        out["sharpness_ratio_min"] = out["detail_emphasis_index_min"]
    return out


def _sharpness_measurements(measurements: dict[str, Any]) -> dict[str, Any]:
    """Map native CV sharpness measurements onto legacy scorer keys."""
    out = dict(measurements)
    if "subject_sharpness" not in out and "subject_laplacian_variance" in out:
        out["subject_sharpness"] = out["subject_laplacian_variance"]
    if "sharpness_ratio" not in out and "detail_emphasis_index" in out:
        out["sharpness_ratio"] = out["detail_emphasis_index"]
    return out


CV_RULES = {
    "exposure_brightness": score_exposure,
    "contrast": score_contrast,
    "color_palette_fit": score_palette,
    "framing_subject_position": score_framing,
    "sharpness_subject_emphasis": score_sharpness,
}


def _pass_fail(
    measurements: dict[str, Any],
    params: dict[str, Any],
    bounds: tuple[tuple[str, str, str], ...],
) -> RuleOutcome:
    unset = [param for _, param, _ in bounds if _optional_bound(params, param) is None]
    if unset:
        return unavailable(_PASS_FAIL, "Rubric thresholds unset: " + ", ".join(unset))

    evidence: list[str] = []
    failures: list[str] = []
    for measurement, param, op in bounds:
        actual = _as_float(measurements.get(measurement))
        if actual is None:
            return unavailable(_PASS_FAIL, f"Missing measurement {measurement}.")
        bound = _as_bound(params[param], param)
        symbol = ">=" if op == "gte" else "<="
        passed = actual >= bound if op == "gte" else actual <= bound
        actual_text, bound_text = _num(actual), _num(bound)
        shown_actual, shown_bound = float(actual_text), float(bound_text)
        shown_passed = shown_actual >= shown_bound if op == "gte" else shown_actual <= shown_bound
        if shown_passed != passed:
            actual_text, bound_text = repr(actual), repr(bound)
        detail = f"{measurement} {actual_text} {symbol} {param} {bound_text}"
        evidence.append(detail)
        if not passed:
            failures.append(detail)
    if failures:
        return RuleOutcome(0.0, _OK, _PASS_FAIL, tuple(failures), tuple(evidence))
    return RuleOutcome(100.0, _OK, _PASS_FAIL, (), tuple(evidence))


def _optional_bound(params: dict[str, Any], name: str) -> float | None:
    if name not in params or params[name] is None:
        return None
    return _as_bound(params[name], name)


def _as_bound(value: Any, name: str) -> float:
    number = _as_float(value)
    if number is None:
        raise ValueError(f"Rubric param {name} must be a finite number.")
    return number


def _as_float(value: Any) -> float | None:
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        return None
    number = float(value)
    if not math.isfinite(number):
        return None
    return number


def _integer_param(params: dict[str, Any], name: str, default: int) -> int:
    if name not in params or params[name] is None:
        return default
    value = params[name]
    if isinstance(value, bool) or not isinstance(value, int):
        raise TypeError(f"Rubric param {name} must be an integer.")
    return value


def _num(value: float) -> str:
    return format(value, ".6g")
