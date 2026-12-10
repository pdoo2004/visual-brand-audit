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

- The five built-in classes in `cv/criteria/` measure the image in `analyze()`. Each `score(measurements, params)` validates its inputs and applies the rubric thresholds. Palette passes at or below `palette_distance_max`. Framing accepts either position target and requires the edge margin when configured. A sharpness failure with intentional motion goes to review. [CV criteria](../src/brandlens/cv/criteria)
- `CriterionBase` describes the scoring contract with the `ScoreDecision` type. A scorer can return pass or fail, a finite 0–100 score, a review reason, or a decision with an explanation. `NotImplemented` requests registry lookup. [Base class](../src/brandlens/cv/criterion_base.py)
- `score_image()` checks input availability, calls the configured scorer, converts its return, and applies the rubric weights. A supplied object must match the criterion ID and any explicit implementation ID. Direct calls without an object resolve the named implementation in `CV_REGISTRY` and return needs review if its scorer is unavailable. A legacy rubric that omits `implementation_id` can use the single registered scorer for the criterion. [Scoring engine](../src/brandlens/scoring/engine.py)
- `scoring_common.py` holds the shared result type, numeric checks, and conversion helpers. The score converter takes a decision, optional evidence, and failure reasons. The old `scoring/rules.py` module and its CV rule map were removed. [Shared scoring helpers](../src/brandlens/scoring_common.py)
- The image pipeline and accuracy workflow pass the loaded CV objects to `score_image()`. VLM tone scoring continues to use the rubric’s score mapping. [Image pipeline](../src/brandlens/pipeline.py) · [Accuracy workflow](../accuracy_tests/evaluation.py)

## Behavior and compatibility

`True` becomes 100 and `False` becomes 0. A number is used directly, so numeric `1` means 1/100. A string or `None` requests review. A tuple such as `(False, "Palette distance exceeds the limit.")` supplies evidence. Detailed `RuleOutcome` returns are accepted when score and availability agree.

Missing or invalid required inputs go to review. Reversed brightness or contrast bounds describe an impossible pass range. A nonpositive palette maximum is invalid. If the rubric specifies an edge limit, a missing native margin could be the closest edge. A legacy measurement with an explicit `edge_margin_min` can supply that minimum directly. On `main`, these cases could fail a check, raise an error, or use partial measurements. The engine gives unavailable criteria zero applied weight and redistributes weight among scored criteria. The weighted result stays within the API’s 0–100 range, including when floating-point rounding puts a perfect score slightly above 100.

A partial image can have `overall_score=100` and `flagged=False` when the available criteria pass. Read `status` alongside the score to tell whether some criteria need review.

Remove the obsolete `score_mapping` field from palette entries when migrating a saved rubric. The palette scorer applies its distance limit even if the field is present. An unsupported value caused review on `main`, so a saved rubric containing one can now include palette in its weighted score. Built-in palette output uses `<=` to describe the check in the API and CSV. VLM tone still uses its own mapping. [Palette criterion](../src/brandlens/cv/criteria/color_palette_criterion.py) · [VLM scoring](../src/brandlens/vlm/scoring.py)

The sharpness analyzer measures subject and background detail. The scorer consults `intentional_motion` after a failed check. `True` or a non-null value of the wrong type, such as `"yes"`, sends it to review. `False` or an omitted flag leaves the failed score in place. [Sharpness criterion](../src/brandlens/cv/criteria/subject_sharpness_criterion.py)

The frontend reads the existing results endpoint and fields, including `overall_score`, criterion `score`, `weight`, `availability`, `explanation`, and `evidence`. Built-in CV scores include every active threshold comparison in `evidence`, and failed scores record the missed checks. The existing **Technical details** dropdown uses this evidence to display measurement values and thresholds. Raw measurements are also available in the API's `measurements` field. [API result schema](../src/brandlens/api/schemas/results.py) · [Frontend criterion row](../frontend/src/components/results/CriterionRow.tsx)

Built-in CV comparisons accept finite real scalars, including `np.float32` and `np.int64`. They convert values to Python numbers before comparing, so NumPy cannot round a threshold to the measurement's narrower type. Booleans, arrays, and non-finite values are invalid numeric inputs. When formatting would hide a failed check, the evidence uses the same precise reading for both bounds. Scores can differ from `main` for very large integers that lose precision when converted to floats. [Shared scoring helpers](../src/brandlens/scoring_common.py)

The API and CSV include the specific review reason, including revised messages for invalid thresholds and intentional motion. The existing frontend displays generic review text for unavailable criteria and shows criterion rows for scored and partial images. When every criterion needs review, the image status is `failed`. For custom numeric scores, the existing criterion badges show Pass at 70 or above, Needs review from 60 to below 70, and Fail below 60. [Frontend image detail](../frontend/src/pages/ImageDetailPage.tsx) · [Criterion status](../frontend/src/lib/results.ts)

For Python callers migrating from `brandlens.scoring.rules`, use `brandlens.scoring.score_image()` for weighted results. Standalone CV scoring through the registry loads the installed CV dependencies. Individual CV `score()` methods return the raw decision. Direct VLM tone scoring is available through `brandlens.vlm.scoring.score_tone()`. [Contributor guide](developer/How_to_add_a_CV_criterion.md) · [Package extension guide](developer/Adding_custom_CV_implementations.md)

## Verification

- `ruff check .` passed. `python -m pytest tests/ -q` passed 672 tests and 271 subtests. One cleanup test skipped because directory symlinks were unavailable.
- Scores, weights, and availability matched `main` in 1,152 comparisons across six checked-in rubrics and 12 fixture photos. Threshold values matched in the evidence. Palette failure evidence now uses `<=`, the shared format for an upper bound.
- The latest comparison with `main` matched 5,000 CV decisions and 1,000 VLM scores on generated inputs. A separate run with the Capital One rubric matched measurements, scores, and availability across 12 fixture photos, each processed with and without a fixed subject detector at a 512-pixel resize limit.
- The accuracy workflow processed 30 photos using recorded subject detections. All 150 numeric CV results and review decisions matched `main`.
- Frontend lint and build passed. A photo upload through the real API produced pass, fail, and needs-review rows that the existing frontend schema accepted and the image details component rendered.
- API uploads with NumPy brightness readings verified plain numeric measurements and the correct **FAILED** and **OK** states in the existing Technical details component.

Model scoring was exercised with fixture judgments. The accuracy run replayed recorded subject detections.
