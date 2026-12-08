# [9.8] CV analysis and scoring handover

The Capital One handover refactor puts computer vision (CV) measurements and scoring rules in the same criterion class. The comparison baseline is `main` at commit `317f611`.

## Implementation changes

- The five built-in classes in `cv/criteria/` measure the image in `analyze()`. Each `score(measurements, params)` validates its inputs and applies the rubric thresholds. Palette passes at or below `palette_distance_max` and ignores any old palette `score_mapping` field. Framing explicitly accepts either position target and requires the edge margin when configured. A sharpness failure with intentional motion goes to review. [CV criteria](../src/brandlens/cv/criteria)
- `CriterionBase` describes the scoring contract with the `ScoreDecision` type. A scorer can return pass or fail, a finite 0–100 score, a review reason, or a decision with an explanation. `NotImplemented` requests registry lookup. [Base class](../src/brandlens/cv/criterion_base.py)
- `score_image()` checks input availability, calls the configured scorer, converts its return, and applies the rubric weights. A supplied object must match the criterion ID and any explicit implementation ID. Direct calls without an object resolve the named implementation in `CV_REGISTRY` and return needs review if its scorer is unavailable. A legacy rubric that omits `implementation_id` can use the single registered scorer for the criterion. [Scoring engine](../src/brandlens/scoring/engine.py)
- `scoring_common.py` holds the shared result type, numeric checks, and conversion helpers. The score converter takes a decision, optional evidence, and failure reasons. Palette compatibility and VLM mapping details live with their respective scorers. The old `scoring/rules.py` module and its CV rule map were removed. [Shared scoring helpers](../src/brandlens/scoring_common.py) · [VLM scoring](../src/brandlens/vlm/scoring.py)
- The image pipeline and accuracy workflow pass the loaded CV objects to `score_image()`. VLM tone scoring continues to use the rubric’s score mapping. [Image pipeline](../src/brandlens/pipeline.py) · [Accuracy workflow](../accuracy_tests/evaluation.py)

## Behavior and compatibility

`True` becomes 100 and `False` becomes 0. A number is used directly, so numeric `1` means 1/100. A string or `None` requests review. A tuple such as `(False, "Palette distance exceeds the limit.")` supplies evidence. Detailed `RuleOutcome` returns are accepted when score and availability agree.

Missing or invalid required inputs go to review. This includes reversed brightness or contrast bounds and incomplete native framing margins when an edge limit is set. The engine gives unavailable criteria zero applied weight and redistributes weight among scored criteria. The weighted result stays within the API’s 0–100 range, including when floating-point rounding puts a perfect score slightly above 100.

A partial image can have `overall_score=100` and `flagged=False` when the available criteria pass. Read `status` alongside the score to tell whether some criteria need review.

The sharpness analyzer measures subject and background detail. Intentional-motion review applies when the caller supplies `intentional_motion=True` in the measurements passed to the scorer. [Sharpness criterion](../src/brandlens/cv/criteria/subject_sharpness_criterion.py)

The frontend reads the existing results endpoint and fields, including `overall_score`, criterion `score`, `weight`, `availability`, `explanation`, and `evidence`. Built-in CV scores include every active threshold comparison in `evidence`, and failed scores record the missed checks. The existing **Technical details** dropdown uses this evidence to display measurement values and thresholds. Raw measurements are also available in the API's `measurements` field. [API result schema](../src/brandlens/api/schemas/results.py) · [Frontend criterion row](../frontend/src/components/results/CriterionRow.tsx)

The existing frontend displays generic review text for unavailable criteria. It renders criterion rows for scored and partial images. When every criterion needs review, the image status is `failed` and reviewers can read the specific reasons in the API's criterion explanations. [Frontend image detail](../frontend/src/pages/ImageDetailPage.tsx)

For Python callers migrating from `brandlens.scoring.rules`, use `brandlens.scoring.score_image()` for weighted results. Individual CV `score()` methods return the raw decision. Direct VLM tone scoring is available through `brandlens.vlm.scoring.score_tone()`. [Contributor guide](developer/How_to_add_a_CV_criterion.md) · [Package extension guide](developer/Adding_custom_CV_implementations.md)

## Verification

- `ruff check .` passed. `python -m pytest tests/ -q` passed 650 tests and 271 subtests.
- Scores, weights, and availability matched `main` in 1,152 comparisons across six checked-in rubrics and 12 fixture photos. Threshold values matched in the evidence. Palette failure evidence now uses `<=`, the shared format for an upper bound.
- A 5,000-case synthetic check matched `25ab2ba` on scores, availability, review reasons, and evidence before the palette wording update.
- The accuracy workflow processed 30 photos using recorded subject detections. All 150 numeric CV results and review decisions matched `main`.
- Frontend lint and build passed. A photo upload through the real API produced pass, fail, and needs-review rows that the existing frontend schema accepted and the image details component rendered.

Model scoring was exercised with fixture judgments. The accuracy run replayed recorded subject detections.
