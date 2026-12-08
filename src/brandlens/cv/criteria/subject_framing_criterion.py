"""Measure and evaluate primary-subject placement against configured rules."""

from math import hypot, isfinite
from typing import Any

from brandlens.scoring_common import (
    RuleOutcome,
    _as_float,
    _check_thresholds,
    _score_thresholds,
    score_result,
)

from ..criterion_base import CriterionBase
from ..cv_input import CVInput


class SubjectFramingCriterion(CriterionBase):
    """Box center, coverage, edge margins and distance to composition anchors.

    Distances use pixel geometry divided by the image diagonal, preserving
    aspect ratio. Margins use the relevant image dimension. A small distance
    to a thirds intersection is a measurement, not a universally good score.
    Box coverage is not segmented subject area. Edge proximity does not prove
    that a subject was cropped.
    """

    criterion_id = "framing_subject_position"
    implementation_id = "normalized_subject_box_geometry"
    method_version = "1"

    def __init__(self, settings: dict[str, Any] | None = None):
        super().__init__(settings, defaults=self.default_settings())

    @classmethod
    def settings_spec(cls) -> dict[str, Any]:
        return {
            "edge_margin_fraction": {
                "type": "number",
                "default": 0.02,
                "description": "Near-edge cutoff, 0–0.5.",
            }
        }

    @classmethod
    def measurement_specs(cls) -> dict[str, Any]:
        return {
            "subject_center_x": {"type": "number", "unit": "fraction"},
            "subject_center_y": {"type": "number", "unit": "fraction"},
            "subject_box_area_fraction": {"type": "number", "unit": "fraction"},
            "center_distance": {"type": "number", "unit": "image_diagonal_fraction"},
            "nearest_thirds_distance": {
                "type": "number",
                "unit": "image_diagonal_fraction",
            },
            "left_margin": {"type": "number", "unit": "fraction"},
            "right_margin": {"type": "number", "unit": "fraction"},
            "top_margin": {"type": "number", "unit": "fraction"},
            "bottom_margin": {"type": "number", "unit": "fraction"},
            "near_edge": {"type": "boolean", "unit": "boolean"},
        }

    @classmethod
    def input_requirements(cls) -> dict[str, Any]:
        return {**super().input_requirements(), "reliable_subject_region": True}

    def _validate_settings(self, settings: dict[str, Any]) -> None:
        value = settings["edge_margin_fraction"]
        if isinstance(value, bool) or not isinstance(value, (int, float)):
            raise TypeError("edge_margin_fraction must be a number.")
        if not isfinite(value) or not 0 <= value <= 0.5:
            raise ValueError("edge_margin_fraction must be between 0 and 0.5.")

    def analyze(self, data: CVInput) -> dict[str, Any]:
        """Return geometry or an explicit unavailable status for missing subject."""
        if not isinstance(data, CVInput):
            raise TypeError("data must be an AnalysisInput.")
        data.__post_init__()  # Revalidate the borrowed, mutable Pillow image.
        box = data.subject_region
        if box is None or not box.reliable:
            return self._make_result(
                {},
                status="unavailable_needs_review",
                reasons=[data.subject_unavailable_reason or
                         "Primary subject region is missing or unreliable."],
            )
        width, height = data.image.size
        diagonal = hypot(width, height)
        cx = (box.left + box.right) / 2
        cy = (box.top + box.bottom) / 2
        margins = {
            "left_margin": box.left, "right_margin": 1 - box.right,
            "top_margin": box.top, "bottom_margin": 1 - box.bottom,
        }
        measurements = {
            "subject_center_x": cx,
            "subject_center_y": cy,
            "subject_box_area_fraction": (box.right - box.left) * (box.bottom - box.top),
            # Measure offsets in pixels before normalizing by the diagonal to account
            # for the image's aspect ratio.
            "center_distance": hypot((cx - 0.5) * width, (cy - 0.5) * height) / diagonal,
            "nearest_thirds_distance": min(
                hypot((cx - x) * width, (cy - y) * height) / diagonal
                for x in (1 / 3, 2 / 3) for y in (1 / 3, 2 / 3)
            ),
            **margins,
            "near_edge": any(
                value <= self._settings["edge_margin_fraction"]
                for value in margins.values()
            ),
        }
        result = self._make_result(measurements)
        result["subject_region"] = box.to_dict()
        return result

    @staticmethod
    def score(measurements: dict[str, Any], params: dict[str, Any]) -> RuleOutcome | str:
        """Pass near the center or thirds, and inside any configured margin."""
        measurements = _framing_measurements(measurements)
        params = _framing_params(params)
        position_bounds = (
            ("center_offset", "<=", "center_offset_max"),
            ("thirds_offset", "<=", "thirds_offset_max"),
        )
        active_bounds = tuple(
            bound for bound in position_bounds if params.get(bound[2]) is not None
        )
        if not active_bounds:
            return "Rubric thresholds unset: center_offset_max and thirds_offset_max."

        for _, _, threshold in active_bounds:
            if _as_float(params[threshold]) is None:
                return f"Invalid threshold {threshold}."
        for measurement, _, _ in active_bounds:
            if _as_float(measurements.get(measurement)) is None:
                return f"Missing or invalid measurement {measurement}."

        margin_min = params.get("edge_margin_min")
        if margin_min is not None:
            if _as_float(margin_min) is None:
                return "Invalid threshold edge_margin_min."
            if _as_float(measurements.get("edge_margin_min")) is None:
                return "Missing or invalid measurement edge_margin_min."

        # _score_thresholds() requires every bound to pass. For position,
        # either center or thirds can pass. The edge margin is a separate
        # requirement when configured.
        position_checks = _check_thresholds(measurements, params, active_bounds)
        evidence = [detail for _, detail in position_checks]
        failures: list[str] = []
        if not any(passed for passed, _ in position_checks):
            failures.append("subject is outside every configured center and thirds bound")
        if margin_min is not None:
            margin = _score_thresholds(
                measurements,
                {"params.edge_margin_min": margin_min},
                (("edge_margin_min", ">=", "params.edge_margin_min"),),
            )
            evidence.extend(margin.evidence)
            failures.extend(margin.reasons)
        return score_result(not failures, evidence=tuple(evidence), reasons=tuple(failures))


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
        # A missing side could be the closest edge, so require all four margins.
        if len(present) == len(margins):
            out["edge_margin_min"] = min(present)
    return out
