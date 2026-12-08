# [9.8] CV analysis and scoring handover

The Capital One handover refactor puts computer vision (CV) measurements and scoring rules in the same criterion class. The comparison baseline is `main` at commit `317f611`.

## Follow one photo through the code

1. Load the rubric with `load_cv_config()`. It returns `(rubric, criteria)`. A CV entry's `criterion_id` names the attribute, and `implementation_id` selects the class. The class uses `settings` to measure the image and `params` to score those measurements. [Configuration loader](../src/brandlens/config.py)
2. Start with `score_photo()` for a loaded Pillow image. It filters by geometry, corrects orientation, converts to RGB/sRGB, and resizes when configured. It then calls `score_standardized_image()`, which also accepts an already-standardized image directly. [Image pipeline](../src/brandlens/pipeline.py) · [Preprocessing](../src/brandlens/preprocessing/preprocessor.py)
3. Follow the selected criterion's `analyze()` method. The pipeline shares one `CVInput` across the CV criteria. Framing and sharpness use the same subject box when one is available. For a simple example, brightness measures mean grayscale intensity and the fractions of near-black and near-white pixels. The pipeline requests a model judgment when a VLM criterion is selected. [CV input](../src/brandlens/cv/cv_input.py) · [Brightness criterion](../src/brandlens/cv/criteria/brightness_criterion.py)
4. Read `score_image()` to see how measurements become scores. It calls the selected implementation's `score()`, records evidence, and applies weights. A score of `0` participates in the average. A review result has `score=None` and receives zero applied weight. [Scoring engine](../src/brandlens/scoring/engine.py)
5. Read the returned `(scored, cv_results, vlm_results)` together. `scored` contains the criterion rows and weighted image score. The other dictionaries carry raw measurements and model judgments. The frontend's **Technical details** dropdown reads the comparisons in each scored row's `evidence`. [Result schema](../src/brandlens/api/schemas/results.py) · [Criterion row](../frontend/src/components/results/CriterionRow.tsx)

For a webpage URL, start at `run_crawler_pipeline()`. It discovers, downloads, and deduplicates images, then sends each unique image through `score_photo()`. [Crawler pipeline](../src/brandlens/crawler_pipeline.py)

## Implementation changes

- The five built-in classes in `cv/criteria/` measure the image in `analyze()`. Each `score(measurements, params)` validates its inputs and applies the rubric thresholds. Palette passes at or below `palette_distance_max` and ignores any old palette `score_mapping` field. Framing explicitly accepts either position target and requires the edge margin when configured. A sharpness failure with intentional motion goes to review. [CV criteria](../src/brandlens/cv/criteria)
- `CriterionBase` describes the scoring contract with the `ScoreDecision` type. A scorer can return pass or fail, a finite 0–100 score, a review reason, or a decision with an explanation. `NotImplemented` requests registry lookup. [Base class](../src/brandlens/cv/criterion_base.py)
- `score_image()` checks input availability, calls the configured scorer, converts its return, and applies the rubric weights. A supplied object must match the criterion ID and any explicit implementation ID. Direct calls without an object resolve the named implementation in `CV_REGISTRY` and return needs review if its scorer is unavailable. A legacy rubric that omits `implementation_id` can use the single registered scorer for the criterion. [Scoring engine](../src/brandlens/scoring/engine.py)
- `scoring_common.py` holds the shared result type, numeric checks, and conversion helpers. The score converter takes a decision, optional evidence, and failure reasons. The old `scoring/rules.py` module and its CV rule map were removed. [Shared scoring helpers](../src/brandlens/scoring_common.py)
- The image pipeline and accuracy workflow pass the loaded CV objects to `score_image()`. VLM tone scoring continues to use the rubric’s score mapping. [Image pipeline](../src/brandlens/pipeline.py) · [Accuracy workflow](../accuracy_tests/evaluation.py)

## Behavior and compatibility

`True` becomes 100 and `False` becomes 0. A number is used directly, so numeric `1` means 1/100. A string or `None` requests review. A tuple such as `(False, "Palette distance exceeds the limit.")` supplies evidence. Detailed `RuleOutcome` returns are accepted when score and availability agree.

Missing or invalid required inputs go to review. This includes reversed brightness or contrast bounds, a nonpositive palette maximum, and incomplete native framing margins when an edge limit is set. On `main`, these cases could fail a check, raise an error, or use partial measurements. The engine gives unavailable criteria zero applied weight and redistributes weight among scored criteria. The weighted result stays within the API’s 0–100 range, including when floating-point rounding puts a perfect score slightly above 100.

A partial image can have `overall_score=100` and `flagged=False` when the available criteria pass. Read `status` alongside the score to tell whether some criteria need review.

The palette scorer applies its configured distance limit even if a rubric has a `score_mapping` value that `main` would have sent to review. Built-in palette output uses `<=` to describe the check in the API and CSV. VLM tone still uses its own mapping. [Palette criterion](../src/brandlens/cv/criteria/color_palette_criterion.py) · [VLM scoring](../src/brandlens/vlm/scoring.py)

The sharpness analyzer measures subject and background detail. A failing sharpness check goes to review when the caller supplies `intentional_motion=True`. A non-null value of the wrong type, such as `"yes"`, also sends a failing check to review. [Sharpness criterion](../src/brandlens/cv/criteria/subject_sharpness_criterion.py)

The frontend reads the existing results endpoint and fields, including `overall_score`, criterion `score`, `weight`, `availability`, `explanation`, and `evidence`. Built-in CV scores include every active threshold comparison in `evidence`, and failed scores record the missed checks. The existing **Technical details** dropdown uses this evidence to display measurement values and thresholds. Raw measurements are also available in the API's `measurements` field. [API result schema](../src/brandlens/api/schemas/results.py) · [Frontend criterion row](../frontend/src/components/results/CriterionRow.tsx)

Evidence uses plain numeric text for Python and NumPy values. When rounding would change a comparison, the evidence uses the same precise measurement in both bounds of the range. Scores can differ from `main` for very large integers that lose precision when converted to floats. [Shared scoring helpers](../src/brandlens/scoring_common.py)

The API and CSV include the specific review reason, including revised messages for invalid thresholds and intentional motion. The existing frontend displays generic review text for unavailable criteria and shows criterion rows for scored and partial images. When every criterion needs review, the image status is `failed`. For custom numeric scores, the existing criterion badges show Pass at 70 or above, Needs review from 60 to below 70, and Fail below 60. [Frontend image detail](../frontend/src/pages/ImageDetailPage.tsx) · [Criterion status](../frontend/src/lib/results.ts)

For Python callers migrating from `brandlens.scoring.rules`, use `brandlens.scoring.score_image()` for weighted results. Standalone CV scoring through the registry loads the installed CV dependencies. Individual CV `score()` methods return the raw decision. Direct VLM tone scoring is available through `brandlens.vlm.scoring.score_tone()`. [Contributor guide](developer/How_to_add_a_CV_criterion.md) · [Package extension guide](developer/Adding_custom_CV_implementations.md)

## Verification

- `ruff check .` passed. `python -m pytest tests/ -q` passed 653 tests and 271 subtests.
- Scores, weights, and availability matched `main` in 1,152 comparisons across six checked-in rubrics and 12 fixture photos. Threshold values matched in the evidence. Palette failure evidence now uses `<=`, the shared format for an upper bound.
- The latest comparison with `main` matched 5,000 CV decisions and 1,000 VLM scores on generated inputs. A separate run with the Capital One rubric matched measurements, scores, and availability across 12 fixture photos, each processed with and without a fixed subject detector at a 512-pixel resize limit.
- The accuracy workflow processed 30 photos using recorded subject detections. All 150 numeric CV results and review decisions matched `main`.
- Frontend lint and build passed. A photo upload through the real API produced pass, fail, and needs-review rows that the existing frontend schema accepted and the image details component rendered.
- Two API uploads with NumPy readings just outside the brightness limits showed the precise readings and **FAILED** in the existing Technical details component when rendered in a test.

Model scoring was exercised with fixture judgments. The accuracy run replayed recorded subject detections.
