"""Whole-image brightness criterion."""

from typing import Any

import numpy as np

from brandlens.scoring_common import RuleOutcome, _as_number, _score_thresholds

from ..criterion_base import CriterionBase
from ..cv_input import CVInput
from ._intensity import get_intensity, measure_fractions, validate_cutoffs


class BrightnessCriterion(CriterionBase):
    """Measure mean intensity and extreme-intensity fractions.

    Settings: near_black_max (default 10), near_white_min (default 245).
    A partial dictionary overrides just the supplied defaults. Cutoffs describe
    measurements, not acceptable brand exposure. Input must be RGB/sRGB.
    """

    criterion_id = "exposure_brightness"
    implementation_id = "pillow_grayscale_brightness"
    method_version = "1"

    def __init__(self, settings: dict[str, Any] | None = None):
        super().__init__(settings, defaults=self.default_settings())

    @classmethod
    def settings_spec(cls) -> dict[str, Any]:
        return {
            "near_black_max": {
                "type": "number",
                "default": 10,
                "description": "0–255; below near_white_min.",
            },
            "near_white_min": {
                "type": "number",
                "default": 245,
                "description": "0–255; above near_black_max.",
            },
        }

    @classmethod
    def measurement_specs(cls) -> dict[str, Any]:
        return {
            "mean_luminance": {"type": "number", "unit": "grayscale_0_255"},
            "near_black_fraction": {"type": "number", "unit": "fraction_0_1"},
            "near_white_fraction": {"type": "number", "unit": "fraction_0_1"},
        }

    def _validate_settings(self, settings: dict[str, Any]) -> None:
        validate_cutoffs(settings)

    def analyze(self, data: CVInput) -> dict[str, Any]:
        """Return mean_luminance (0–255) and fractions (0–1).

        Values use rounded grayscale intensity, not physical luminance.
        Raises TypeError/ValueError for invalid inputs. Does not evaluate
        subject readability, modify the input, or assign a brand score.
        """
        if not isinstance(data, CVInput):
            raise TypeError("data must be an AnalysisInput object.")
        intensity = get_intensity(data.image)
        measurements = {
            "mean_luminance": float(np.mean(intensity)),
            **measure_fractions(intensity, self._settings),
        }
        return self._make_result(
            measurements,
        )

    @staticmethod
    def score(measurements: dict[str, Any], params: dict[str, Any]) -> RuleOutcome | str:
        """Check brightness and clipping against the configured limits."""
        # Analysis cutoffs classify pixels. The rubric sets the allowed mean
        # and fractions.
        bounds = (
            ("mean_luminance", ">=", "mean_luminance_min"),
            ("mean_luminance", "<=", "mean_luminance_max"),
            ("near_black_fraction", "<=", "near_black_fraction_max"),
            ("near_white_fraction", "<=", "near_white_fraction_max"),
        )
        limits = {}
        for _, _, threshold in bounds:
            limit = _as_number(params.get(threshold))
            if limit is None:
                return f"Missing or invalid threshold {threshold}."
            limits[threshold] = limit
        for measurement, _, _ in bounds:
            if _as_number(measurements.get(measurement)) is None:
                return f"Missing or invalid measurement {measurement}."

        if limits["mean_luminance_min"] > limits["mean_luminance_max"]:
            return "mean_luminance_min must be less than or equal to mean_luminance_max."
        return _score_thresholds(measurements, limits, bounds)
