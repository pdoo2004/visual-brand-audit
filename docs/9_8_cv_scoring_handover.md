# [9.8] CV analysis and scoring handover

The Capital One handover refactor puts computer vision (CV) measurements and scoring rules in the same criterion class. The comparison baseline is `main` at commit `317f611`.

## Implementation changes

- The five built-in classes in `cv/criteria/` measure the image in `analyze()` and evaluate those measurements in `score(measurements, params)`. Brightness and contrast check all configured thresholds. Palette uses its maximum distance. Framing accepts the center or thirds target and checks the edge margin when configured. A sharpness failure with intentional motion goes to review. [CV criteria](../src/brandlens/cv/criteria)
- `CriterionBase` describes the scoring contract with the `ScoreDecision` type. A scorer can return pass or fail, a finite 0–100 score, a review reason, or a decision with an explanation. `NotImplemented` lets a measurement-only class use a registered scorer. [Base class](../src/brandlens/cv/criterion_base.py)
- `score_image()` checks input availability, calls the configured scorer, converts its return, and applies the rubric weights. For direct calls, it can resolve a scorer from `CV_REGISTRY`. An explicit implementation ID selects the scorer when several implementations share a criterion ID. Legacy rubrics without an implementation ID work when there is a single matching scorer. [Scoring engine](../src/brandlens/scoring/engine.py)
- `scoring_common.py` holds the shared result type, numeric checks, and conversion helpers. The score converter takes a decision and optional evidence. Palette compatibility and VLM mapping details live with their respective scorers. The old `scoring/rules.py` module and its CV rule map were removed. [Shared scoring helpers](../src/brandlens/scoring_common.py) · [VLM scoring](../src/brandlens/vlm/scoring.py)
- The image pipeline and accuracy workflow pass the loaded CV objects to `score_image()`. VLM tone scoring continues to use the rubric’s score mapping. [Image pipeline](../src/brandlens/pipeline.py) · [Accuracy workflow](../accuracy_tests/evaluation.py)

## Behavior and compatibility

`True` becomes 100 and `False` becomes 0. A number is used directly, so numeric `1` means 1/100. A string or `None` requests review. A tuple such as `(False, "Palette distance exceeds the limit.")` supplies evidence. Detailed `RuleOutcome` returns are accepted when score and availability agree.

Missing or invalid required inputs go to review. This includes reversed brightness or contrast bounds and incomplete native framing margins when an edge limit is set. The engine gives unavailable criteria zero applied weight and redistributes weight among scored criteria. The weighted result stays within the API’s 0–100 range, including when floating-point rounding puts a perfect score slightly above 100.

The frontend reads the existing results endpoint and fields, including `overall_score`, criterion `score`, `weight`, `availability`, `explanation`, and `evidence`. Built-in passes show a general explanation. Failures report the first missed check. The image details page uses its text summary when there are no threshold comparisons to display. [API result schema](../src/brandlens/api/schemas/results.py) · [Frontend criterion row](../frontend/src/components/results/CriterionRow.tsx)

For Python callers migrating from `brandlens.scoring.rules`, use `brandlens.scoring.score_image()` for weighted results. Individual CV `score()` methods return the raw decision. Direct VLM tone scoring is available through `brandlens.vlm.scoring.score_tone()`. [Contributor guide](developer/How_to_add_a_CV_criterion.md) · [Package extension guide](developer/Adding_custom_CV_implementations.md)

## Verification

- `ruff check .` passed. `python -m pytest tests/ -q` passed 638 tests and 271 subtests.
- Scores, weights, and availability matched `main` in 1,152 comparisons across six checked-in rubrics and 12 fixture photos.
- The accuracy workflow processed 30 photos using recorded subject detections. All 150 numeric CV results and review decisions matched `main`.
- Frontend lint and build passed. A photo upload through the real API produced pass, fail, and needs-review rows that the existing frontend schema accepted and the image details component rendered.

Model scoring was exercised with fixture judgments. The accuracy run replayed recorded subject detections.
