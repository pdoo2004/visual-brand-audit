# How to add a CV criterion or implementation

This is a developer guide for the project team. Brand configuration authors can use the catalog to discover existing implementations without editing Python.

For a custom implementation in an application that uses BrandLens, load the rubric with a local registry. [Package extension guide](Adding_custom_CV_implementations.md)

## 1. Implement the shared interface

Create one module under `src/brandlens/cv/criteria/` and subclass `CriterionBase`. Declare:

- `criterion_id`: the stable evaluated attribute.
- `implementation_id`: a unique implementation identifier.
- `method_version`: the calculation version.
- `settings_spec()`: accepted setting names, descriptions, and fresh defaults.
- `_validate_settings()`: type, range, and cross-setting validation.
- `measurement_specs()`: native output names, types, units, and nullability.
- `input_requirements()` when a reliable subject region is needed.
- `analyze(data)`: measurements from one shared `CVInput`.
- `score(measurements, params)` returns pass/fail, a score from 0–100, or a review reason.

Use `_make_result()` to return the existing result envelope. Settings defaults and units come from the specifications, so they do not need a second definition in the registry or JSON schema. The class docstring supplies its catalog description.

Borrow the image without modifying pixels or metadata. Input must already be standardized to RGB/sRGB. Reuse upstream subject information instead of detecting it inside every criterion. Return explicit unavailable/review results with reasons for unsupported image-specific cases. Preserve any meaningful partial measurements. The `analyze()` method only measures; it does not invent a zero or assign a brand score.

Keep the scoring rule in the criterion class. It receives the `measurements`
dictionary and the rubric entry's `params`. Read the thresholds from `params`
and use the measurements already calculated by `analyze()`.

1. Return `True` for 100 or `False` for 0.
2. Return a finite numeric score from 0 to 100 directly.

Return a string when a score cannot be calculated; the engine marks the result
for review and uses the string as its reason. `None` also means review, with a
general reason. The engine checks declared required measurements before calling
`score()`. This example checks a single threshold.

```python
from brandlens.cv.criterion_base import CriterionBase
from brandlens.scoring_common import _as_float

class ExampleCriterion(CriterionBase):
    # Define the IDs, settings, measurement specifications, and analyze() too.

    @staticmethod
    def score(measurements, params):
        distance = _as_float(measurements.get("example_distance"))
        maximum = _as_float(params.get("example_max"))
        if distance is None:
            return "Example distance is missing or invalid."
        if maximum is None:
            return "Example limit is missing or invalid."
        if distance > maximum:
            return False, f"example_distance {distance} exceeds example_max {maximum}"
        return True, f"example_distance {distance} <= example_max {maximum}"
```

`_as_float()` converts finite inputs such as `np.float32` and `np.int64` to Python
floats before comparison. It returns `None` for booleans, arrays, and non-finite
values so the scorer can request review.

Return `(False, "reason")` to explain a failure, or plain `False` for a general
explanation. A `(score, explanation)` tuple can also attach evidence to a pass
or direct score. The built-in methods declare their bounds as triples of
measurement name, relation, and threshold name. Their shared helper evaluates
each active comparison for the detailed result. It requires at least one bound
and accepts `>=` and `<=`. Framing applies its center-or-thirds decision in its
own `score()` method. The **Technical details** dropdown displays evidence in
the form `measurement value >= threshold value` or
`measurement value <= threshold value`. The image details page uses its text
summary when a result has no threshold comparisons to display.

For a criterion that produces a score itself, `return 75.0` is also valid.
Convert its score to 0–100 in the criterion. The VLM maps its 1–5 rating using
its rubric settings. Python and NumPy scalars are supported. A numeric `1`
means 1/100. The boolean `True` becomes 100/100. For detailed `RuleOutcome`
returns, `ok` requires a finite 0–100 score and `unavailable_needs_review`
requires a null score. The engine rejects invalid returns before aggregation.

Built-in criteria return a review reason when a required scoring threshold or
measurement is missing or invalid. This includes reversed minimum and maximum
bounds and incomplete native framing margins when an edge limit applies. The
engine excludes criteria needing review from the overall score and redistributes
their weight among scored criteria.

For example, `BrightnessCriterion.analyze()` measures mean luminance and extreme
pixel fractions, while `BrightnessCriterion.score()` compares those values with
the configured bounds. Measurement settings such as `near_black_max` belong in
`settings`; scoring parameters such as `near_black_fraction_max` belong in
`params`. They serve different purposes and remain configurable in the JSON.

An alternate implementation can share an existing criterion ID but must have its own implementation ID. Compatible output names alone are insufficient: units and measurement meanings must also fit the evaluator. An implementation can inherit a compatible scoring method or supply its own. Changed semantics require review and appropriate calibration.

## 2. Register the class

In `cv/registry.py`, import the class and add it to `_IMPLEMENTATIONS`. The dictionary is built from each class's own `implementation_id`. Duplicate implementation IDs are rejected at import.

```python
CV_REGISTRY[implementation_id]  # Returns a class, not an instance or wrapper.
```

Do not repeat descriptions, defaults, units, or calculation logic here.

## 3. Inspect the catalog

```python
from brandlens.cv.registry import get_cv_catalog

catalog = get_cv_catalog()
```

The catalog is JSON-compatible and describes implementations without constructing criterion instances. Its `include_defaults=False` option omits defaults from the descriptions.

## 4. Configure a complete rubric entry

The CV entry chooses `criterion_id`, `implementation_id`, `settings`, and `required_measurements`. Keep scoring parameters under `params`; retain the schema's other required entry fields. The following is a field fragment, not a complete rubric:

```json
{
  "criterion_id": "exposure_brightness",
  "implementation_id": "pillow_grayscale_brightness",
  "settings": {"near_black_max": 20},
  "required_measurements": ["mean_luminance", "near_black_fraction", "near_white_fraction"],
  "params": {
    "mean_luminance_min": 40,
    "mean_luminance_max": 215,
    "near_black_fraction_max": 0.2,
    "near_white_fraction_max": 0.2
  }
}
```

The full rubric uses schema version 1.1.0. Missing setting values use the implementation defaults. For a palette implementation, the loader explicitly passes the top-level brand palette. Conflicting local palettes are rejected.

## 5. Load and run

```python
from brandlens.config import load_cv_config
from brandlens.cv.cv_input import CVInput
from brandlens.scoring import score_image

rubric, criteria = load_cv_config("config/brand_standards.json")
# image is a caller-owned, already standardized RGB/sRGB Pillow image.
# Supply a reliable subject_region when running subject-based criteria.
data = CVInput(image)
cv_results = {cid: criterion.analyze(data) for cid, criterion in criteria.items()}
scored = score_image(rubric, cv_results=cv_results, cv_criteria=criteria)
```

The shared loader lives at `src/brandlens/config.py`; CV implementations and their registry live under `cv/`. The loader validates the rubric against the JSON schema and checks CV settings and requested measurements before constructing CV instances. VLM entries and scoring parameters stay in `rubric` for their components; this loader does not validate the VLM's supported tones or the scorer's rule semantics. The scoring engine checks availability, calls each configured criterion's `score()` method, applies weights, and computes the image result. There is no additional registry helper class, config container, or analyzer class to extend.

Pass the loaded `criteria` as `cv_criteria` to use the configured objects. Each
object must match the rubric's `criterion_id` and any explicit
`implementation_id`. When scoring directly with `cv_results` alone, the engine
looks up the exact implementation in `CV_REGISTRY`. If that scorer is
unavailable, the criterion needs review. A legacy rubric that omits
`implementation_id` can use the single registered scorer for the criterion.

**Migration**

Use `brandlens.scoring.score_image()` for the weighted result with evidence and
availability. Call `BrightnessCriterion.score()` for the raw brightness
decision. VLM tone scoring lives in `brandlens.vlm.scoring`. These entry points
replace direct imports from `brandlens.scoring.rules`.

Load configuration once before processing a batch, then reuse `(rubric, criteria)` for each image. A JSON file source uses `brand_standards.schema.json` beside that file by default. A dictionary source uses the repository's `config/brand_standards.schema.json`. Pass `schema_path` explicitly when storing configuration and schema separately.

If an implementation declares new measurement names, its scoring method must support their names and semantics before end-to-end scoring can be claimed. New output arrays/objects must be validated by the implementation and its tests; the loop does not perform generic nested-result validation.

## 6. Verify

Add tests for the new CV source module. Cover meaningful numerical fixtures, supported settings, invalid settings, input preservation, applicable unavailable cases, and scoring decisions at configured boundaries. Add an integration case proving JSON settings reach the class and unsupported requested measurements fail before analysis. Verify that the configured class's `score()` is called and that direct `score_image()` calls still work where applicable.

Update the catalog-inventory expectations in `tests/cv/test_registry.py` when adding a new registered criterion. An alternative implementation of the same criterion can share its criterion ID. Run the relevant criterion and scoring tests, plus the bridge/discovery tests:

```bash
python -m pytest tests/test_config.py tests/cv/test_registry.py
```

Update the example notebook and document new scorer dependencies when applicable.
