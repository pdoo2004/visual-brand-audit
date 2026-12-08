"""Whole-image brightness criterion."""

from typing import Any

import numpy as np

from brandlens.scoring_common import _as_float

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
    def score(measurements: dict[str, Any], params: dict[str, Any]) -> bool | str | tuple[bool, str]:
        """Check brightness and clipping against the configured limits."""
        for name in (
            "mean_luminance_min", "mean_luminance_max",
            "near_black_fraction_max", "near_white_fraction_max",
        ):
            if _as_float(params.get(name)) is None:
                return f"Missing or invalid threshold {name}."
        for name in ("mean_luminance", "near_black_fraction", "near_white_fraction"):
            if _as_float(measurements.get(name)) is None:
                return f"Missing or invalid measurement {name}."

        mean = measurements["mean_luminance"]
        low, high = params["mean_luminance_min"], params["mean_luminance_max"]
        if low > high:
            return "mean_luminance_min must be less than or equal to mean_luminance_max."
        if not low <= mean <= high:
            return False, (
                f"mean_luminance {mean} outside mean_luminance_min {low} "
                f"and mean_luminance_max {high}"
            )
        if measurements["near_black_fraction"] > params["near_black_fraction_max"]:
            return False, (
                f"near_black_fraction {measurements['near_black_fraction']} exceeds "
                f"near_black_fraction_max {params['near_black_fraction_max']}"
            )
        if measurements["near_white_fraction"] > params["near_white_fraction_max"]:
            return False, (
                f"near_white_fraction {measurements['near_white_fraction']} exceeds "
                f"near_white_fraction_max {params['near_white_fraction_max']}"
            )
        return True
