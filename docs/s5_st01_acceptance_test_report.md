# S5-ST01 Final MVP Acceptance Test Report

**Date:** 2026-12-06  
**Branch:** main  
**Run by:** automated (`pytest`) + manual review

---

## Summary

| Gate | Result | Detail |
|---|---|---|
| MVP regression suite | **PASS** | 46/46 tests, 4 subtests, ~4 s |
| Full test suite | **PASS** | 572 passed, 1 skipped, 0 failed, 271 subtests |
| Lint (`ruff check .`) | **PASS*** | 0 fixable errors; 1 pre-existing unfixable `DTZ005` in example notebook |
| Docker smoke | see note | requires Docker Desktop — not run in this session |

*The `DTZ005` error in `examples/3_4_preprocessor_example.ipynb` predates the MVP and cannot be auto-corrected by ruff. It does not affect any production or test code.

---

## MVP acceptance criteria

Each row maps one acceptance criterion to the regression tests that cover it.

| # | Acceptance criterion | SCRUM | Regression tests | Result |
|---|---|---|---|---|
| AC-1 | Photo filter rejects images by geometry | SCRUM-117 | `test_photo_filter` (2) | PASS |
| AC-2 | Images standardized before analysis | SCRUM-118, 128 | `test_preprocessor` (2) | PASS |
| AC-3 | CV criteria each produce a score and explanation | SCRUM-129–132 | `test_brightness_criterion`, `test_contrast_criterion`, `test_color_palette_criterion`, `test_subject_framing_criterion`, `test_subject_sharpness_criterion`, `test_explanations` (16) | PASS |
| AC-4 | VLM client sends a valid request and parses the reply | SCRUM-137, 138 | `test_model_client` (7) | PASS |
| AC-5 | VLM failure falls back to CV-only with a needs-review flag | SCRUM-139 | `test_pipeline` (2), `test_scrum140_integrated_eval` (1) | PASS |
| AC-6 | Scoring engine combines CV + VLM into an overall score | SCRUM-121–123 | `test_explanations` summary tests (2) | PASS |
| AC-7 | API accepts an image upload and returns a job ID | SCRUM-152–155 | `test_health` (1), `test_jobs` (3) | PASS |
| AC-8 | Results and feedback are persisted and retrievable | SCRUM-158–160 | `test_db_results` (2), `test_feedback` (2), `test_results` (1), `test_export` (1) | PASS |
| AC-9 | Full pipeline completes end-to-end on representative images | SCRUM-166, 169 | `test_scrum140_integrated_eval` (1) | PASS |
| AC-10 | Batch orchestration processes multiple images and isolates failures | SCRUM-167 | `test_batch_orchestration` (3) | PASS |

All 10 acceptance criteria pass.

---

## Full regression test list

```
tests/api/test_batch_orchestration.py::test_every_image_is_processed_exactly_once
tests/api/test_batch_orchestration.py::test_one_failing_image_does_not_stop_the_batch
tests/api/test_batch_orchestration.py::test_mixed_batch_reports_per_image_status
tests/api/test_db_results.py::test_store_then_retrieve_by_job_id
tests/api/test_db_results.py::test_unavailable_criterion_is_stored_with_null_score
tests/api/test_export.py::test_export_endpoint_returns_a_csv_download
tests/api/test_feedback.py::test_whole_image_feedback_is_stored_and_returned
tests/api/test_feedback.py::test_feedback_shows_up_in_job_results
tests/api/test_health.py::test_health_returns_ok_and_version
tests/api/test_jobs.py::test_submit_returns_202_with_job_id
tests/api/test_jobs.py::test_poll_returns_job_status_with_progress
tests/api/test_jobs.py::test_background_worker_completes_job
tests/api/test_model_client.py::test_valid_reply_returns_criteria
tests/api/test_model_client.py::test_request_is_openai_chat_shape
tests/api/test_model_client.py::test_one_retry_then_success
tests/api/test_model_client.py::test_two_failures_raise_model_failure[*] (×4 parametrized)
tests/api/test_results.py::test_completed_job_returns_images_criteria_and_summary
tests/cv/test_brightness_criterion.py::TestBrightnessCriterion::test_black_white_mean
tests/cv/test_brightness_criterion.py::TestBrightnessCriterion::test_result_contract
tests/cv/test_color_palette_criterion.py::TestColorPaletteCriterion::test_known_black_white_weighted_distance
tests/cv/test_color_palette_criterion.py::TestColorPaletteCriterion::test_result_schema_json_and_input_preservation
tests/cv/test_contrast_criterion.py::TestContrastCriterion::test_equal_black_white_maximum_std
tests/cv/test_contrast_criterion.py::TestContrastCriterion::test_result_contract
tests/cv/test_subject_framing_criterion.py::TestSubjectFramingCriterion::test_center_coverage_margins
tests/cv/test_subject_framing_criterion.py::TestSubjectFramingCriterion::test_thirds_anchor
tests/cv/test_subject_sharpness_criterion.py::TestSubjectSharpnessCriterion::test_blur_reduces_detail
tests/cv/test_subject_sharpness_criterion.py::TestSubjectSharpnessCriterion::test_known_laplacian_variance_and_emphasis
tests/preprocessing/test_photo_filter.py::TestFilterPhoto::test_rejects_aspect_ratio_above_maximum
tests/preprocessing/test_photo_filter.py::TestFilterPhoto::test_rejects_short_side_below_minimum
tests/preprocessing/test_preprocessor.py::TestPreprocessor::test_filter_runs_before_resize
tests/preprocessing/test_preprocessor.py::TestPreprocessor::test_single_image_returns_new_rgb_image
tests/scoring/test_explanations.py::TestExplanations::test_attach_explanations_ready_for_persistence
tests/scoring/test_explanations.py::TestExplanations::test_fail_explanation_cites_reason
tests/scoring/test_explanations.py::TestExplanations::test_pass_explanation_cites_evidence
tests/scoring/test_explanations.py::TestExplanations::test_summary_identifies_partial_and_review
tests/scoring/test_explanations.py::TestExplanations::test_summary_notes_flagged
tests/scoring/test_explanations.py::TestExplanations::test_vlm_explanation_includes_label_and_evidence
tests/test_pipeline.py::test_vlm_model_failure_becomes_unavailable_envelope
tests/test_pipeline.py::test_score_image_partial_when_vlm_unavailable
tests/test_scrum140_integrated_eval.py::test_integrated_pipeline_scores_sample_with_explanations
tests/test_scrum140_integrated_eval.py::test_integrated_pipeline_survives_vlm_failure
```

---

## Notes

- The regression suite has no external dependencies (no Ollama, no network, no GPU). It uses mocked VLM responses and an in-memory SQLite database and completes in ~4 seconds.
- The 1 skipped test in the full suite is an optional subject-detection test that requires model weights not present in the CI environment; it is not an MVP acceptance criterion.
- The frontend and URL-submission workflow are not covered by the regression suite. Manual smoke testing of the UI should be performed before the final demo if the demo machine has Docker available.
