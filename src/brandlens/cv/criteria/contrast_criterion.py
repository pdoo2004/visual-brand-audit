"""Whole-image contrast criterion."""

from typing import Any

import numpy as np

from brandlens.scoring_common import RuleOutcome, _as_number, _score_thresholds

from ..criterion_base import CriterionBase
from ..cv_input import CVInput
from ._intensity import get_intensity, measure_fractions, validate_cutoffs


class ContrastCriterion(CriterionBase):
    """Measure intensity spread and extreme-intensity fractions.

    Settings: near_black_max (default 10), near_white_min (default 245).
    Input must already be RGB/sRGB. Population std and linear percentiles
    match the original measurement definitions. The analyze method does not
    apply brand scoring; score evaluates the measurements against the rubric.
    """

    criterion_id = "contrast"
    implementation_id = "pillow_grayscale_contrast"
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
            "luminance_std": {"type": "number", "unit": "grayscale_0_255"},
            "p5_p95_range": {"type": "number", "unit": "grayscale_0_255"},
            "near_black_fraction": {"type": "number", "unit": "fraction_0_1"},
            "near_white_fraction": {"type": "number", "unit": "fraction_0_1"},
        }

    def _validate_settings(self, settings: dict[str, Any]) -> None:
        validate_cutoffs(settings)

    def analyze(self, data: CVInput) -> dict[str, Any]:
        """Return luminance_std, p5_p95_range and extreme fractions.

        Population standard deviation ranges from 0 to 127.5. P95 minus P5
        ranges from 0 to 255. Fractions range from 0 to 1. This measures global
        spread, not subject/background separation. Invalid inputs raise errors.
        """
        if not isinstance(data, CVInput):
            raise TypeError("data must be an AnalysisInput object.")
        intensity = get_intensity(data.image)
        # Percentile spread reduces the effect of isolated bright or dark pixels.
        p5, p95 = np.percentile(intensity, [5, 95], method="linear")
        measurements = {
            "luminance_std": float(np.std(intensity, ddof=0)),
            "p5_p95_range": float(p95 - p5),
            **measure_fractions(intensity, self._settings),
        }
        return self._make_result(
            measurements,
        )

    @staticmethod
    def score(measurements: dict[str, Any], params: dict[str, Any]) -> RuleOutcome | str:
        """Check contrast spread and clipping against the configured limits."""
        bounds = (
            ("luminance_std", ">=", "luminance_std_min"),
            ("luminance_std", "<=", "luminance_std_max"),
            ("p5_p95_range", ">=", "p5_p95_range_min"),
            ("p5_p95_range", "<=", "p5_p95_range_max"),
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

        if limits["luminance_std_min"] > limits["luminance_std_max"]:
            return "luminance_std_min must be less than or equal to luminance_std_max."
        if limits["p5_p95_range_min"] > limits["p5_p95_range_max"]:
            return "p5_p95_range_min must be less than or equal to p5_p95_range_max."
        return _score_thresholds(measurements, limits, bounds)
