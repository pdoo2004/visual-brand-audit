"""Convert a validated VLM tone result to the shared 0–100 score."""

from __future__ import annotations

from typing import Any

from brandlens.scoring_common import _OK, RuleOutcome, unavailable

_TONE_MAP = "linear_1_5_to_0_100"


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
        f"from fit_score_min {low}..fit_score_max {high} -> {score:.6g}"
    )
    return RuleOutcome(score, _OK, mapping, (), (evidence.strip(), trace), label=label)


def _integer_param(params: dict[str, Any], name: str, default: int) -> int:
    value = params.get(name)
    if value is None:
        return default
    if isinstance(value, bool) or not isinstance(value, int):
        raise TypeError(f"Rubric param {name} must be an integer.")
    return value
