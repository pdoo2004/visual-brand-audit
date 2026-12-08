# Add a custom CV criterion or implementation

Use `load_cv_config()` with your own registry to add a CV class from an application that uses BrandLens.

## Choose the IDs

| Field | What it identifies | When to choose a new value |
| --- | --- | --- |
| `criterion_id` | The attribute the rubric evaluates, such as `exposure_brightness`. It also keys measurements and scores. | Your class evaluates a new attribute. |
| `implementation_id` | The specific class that measures and scores that attribute. The registry uses this as its key. | You add a different implementation, including one for an existing criterion ID. |
| `method_version` | The version of the implementation reported with its measurements. | You revise the implementation and want to identify results from the new version. |

Both IDs start with a lowercase letter and can contain lowercase letters, digits, and underscores. A rubric has one entry per criterion ID. When you have alternative implementations for the same criterion, select one with its `implementation_id`.

For example, an alternative brightness analyzer can inherit `criterion_id = "exposure_brightness"` from `BrightnessCriterion` and declare `implementation_id = "studio_brightness"`. Implement any measurement or scoring differences in the subclass. Keep measurement names and units compatible with the rubric that selects it.

## Define a new criterion

Save this example as `landscape_aspect.py` in your application. It measures the width-to-height ratio and passes when that ratio meets the rubric minimum.

```python
from math import inf

from brandlens.cv.criterion_base import CriterionBase
from brandlens.cv.cv_input import CVInput


class LandscapeAspect(CriterionBase):
    """Measure the image's width-to-height ratio."""

    criterion_id = "landscape_aspect"
    implementation_id = "pixel_aspect_ratio"
    method_version = "1.0.0"

    @classmethod
    def measurement_specs(cls):
        return {"aspect_ratio": {"type": "number", "unit": "ratio"}}

    def analyze(self, data: CVInput):
        width, height = data.image.size
        return self._make_result({"aspect_ratio": width / height})

    @staticmethod
    def score(measurements, params):
        ratio = measurements.get("aspect_ratio")
        minimum = params.get("aspect_ratio_min")
        for name, value in (("aspect_ratio", ratio), ("aspect_ratio_min", minimum)):
            if (
                isinstance(value, bool)
                or not isinstance(value, (int, float))
                or not 0 < value < inf
            ):
                return f"{name} must be a finite positive number."
        if ratio < minimum:
            return False, f"aspect_ratio {ratio} >= aspect_ratio_min {minimum}"
        return True
```

`analyze()` borrows the standardized RGB/sRGB image and returns measurements with `_make_result()`. If the implementation has measurement settings, declare their defaults in `settings_spec()` and validate them in `_validate_settings()`. Declare the measurement names and units in `measurement_specs()`. The rubric’s `params` hold the scoring thresholds.

`score()` can return `True` for 100, `False` for 0, or a finite numeric score from 0 to 100. A string explains why review is needed. `None` requests review with a general reason. A tuple can attach an explanation to a decision, as the example does for a failure.

## Add a rubric entry

Copy a valid BrandLens rubric to `my_rubric.json` and use the following entry in its `criteria` list. Keep the rubric’s top-level metadata. If the rubric contains other criteria, use the same weight convention for all selected criteria. [Example rubric](../../config/brand_standards.json)

```json
{
  "criterion_id": "landscape_aspect",
  "implementation_id": "pixel_aspect_ratio",
  "name": "Landscape aspect ratio",
  "definition": "The image meets a minimum width-to-height ratio.",
  "evaluation_evidence": "The image aspect ratio and the rubric minimum.",
  "method": "cv",
  "weight": 1.0,
  "settings": {},
  "required_measurements": ["aspect_ratio"],
  "params": {
    "aspect_ratio_min": 1.2
  }
}
```

The rubric IDs must match the class attributes. Each `required_measurements` name must be declared by the class. The example uses a demonstration minimum of 1.2.

## Register and run it

Put a copy of `brand_standards.schema.json` beside `my_rubric.json` or pass its path explicitly. Extend a copy of `CV_REGISTRY` so you can load built-in criteria alongside your custom class. [Rubric schema](../../config/brand_standards.schema.json)

```python
from PIL import Image

from brandlens.config import load_cv_config
from brandlens.cv.registry import CV_REGISTRY
from brandlens.pipeline import score_standardized_image

from landscape_aspect import LandscapeAspect


implementations = {
    **CV_REGISTRY,
    LandscapeAspect.implementation_id: LandscapeAspect,
}
configuration = load_cv_config(
    "my_rubric.json",
    schema_path="brand_standards.schema.json",
    registry=implementations,
)
selected = [LandscapeAspect.criterion_id]

with Image.new("RGB", (640, 480), "gray") as image:
    scored, cv_results, _ = score_standardized_image(
        image, configuration, criterion_ids=selected
    )

assert scored.overall_score == 100
```

For a direct `score_image()` call, pass the configured objects along with the measurements. The loader uses your local registry to create those objects. The scorer checks each object's criterion and implementation IDs against the rubric.

```python
from brandlens.scoring import score_image

rubric, cv_criteria = configuration
scored = score_image(
    rubric,
    cv_results=cv_results,
    cv_criteria=cv_criteria,
    criterion_ids=selected,
)
```

If you omit `cv_criteria`, `score_image()` looks up the exact implementation ID in the package registry. A custom implementation registered only in your application needs its configured object in the scoring call. An unresolved scorer returns needs review with the requested ID in the reason.

Verify a measurement at the threshold, one below it, and a missing or invalid input that requests review. To ship an implementation in BrandLens itself, register it in the package registry and update the catalog tests. [Contributor guide](How_to_add_a_CV_criterion.md)
