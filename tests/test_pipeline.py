"""Worker integration boundaries: selection, preprocessing, and image ownership."""

import logging
from unittest.mock import Mock

import pytest
from PIL import Image

from brandlens import pipeline
from brandlens.api.model_client import ModelFailure
from brandlens.logger import image_logging_context


@pytest.fixture
def components(monkeypatch):
    cv = Mock()
    cv.input_requirements.return_value = {}
    cv.analyze.return_value = {"measurements": {"example": 10}}
    subject = Mock()
    subject.input_requirements.return_value = {"reliable_subject_region": True}
    rubric = {"criteria": [
        {"criterion_id": "brightness", "method": "cv"},
        {"criterion_id": "subject", "method": "cv"},
        {"criterion_id": "tone_approachability", "method": "vlm",
         "settings": {"target_tone": "premium"}},
    ]}
    scoring = Mock(return_value=object())
    model_run = Mock(return_value={"tone_approachability": {"fit_score": 4}})
    preprocessing = Mock(side_effect=AssertionError("Preprocessing repeated"))
    monkeypatch.setattr(pipeline, "score_image", scoring)
    monkeypatch.setattr(pipeline, "_run_vlm", model_run)
    monkeypatch.setattr(pipeline, "preprocess_image", preprocessing)
    return (rubric, {"brightness": cv, "subject": subject}), scoring, model_run, preprocessing


def test_standardized_selection_skips_unselected_components_and_preserves_image(components):
    configuration, scoring, model_run, preprocessing = components
    detector = Mock()
    image = Image.new("RGB", (100, 100))
    before = image.tobytes()
    try:
        scored, cv, vlm = pipeline.score_standardized_image(
            image, configuration, criterion_ids=["brightness"], subject_detector=detector,
        )
        assert scored is scoring.return_value
        assert cv == {"brightness": configuration[1]["brightness"].analyze.return_value}
        assert vlm == model_run.return_value
        assert configuration[1]["brightness"].analyze.call_args.args[0].image is image
        configuration[1]["subject"].analyze.assert_not_called()
        detector.detect.assert_not_called()
        preprocessing.assert_not_called()
        model_run.assert_called_once_with(image, [], None)
        scoring.assert_called_once_with(
            configuration[0], cv_results=cv, vlm_results=vlm, criterion_ids=["brightness"],
            cv_criteria={"brightness": configuration[1]["brightness"]},
        )
        assert image.tobytes() == before
    finally:
        image.close()


def test_vlm_only_does_not_run_cv(components):
    configuration, scoring, model_run, _ = components
    client = Mock()
    image = Image.new("RGB", (100, 100))
    try:
        _, cv, _ = pipeline.score_standardized_image(
            image, configuration, client, criterion_ids=["tone_approachability"],
        )
        assert cv == {}
        for criterion in configuration[1].values():
            criterion.analyze.assert_not_called()
        assert model_run.call_args.args[2] is client
        assert scoring.call_args.kwargs["criterion_ids"] == ["tone_approachability"]
    finally:
        image.close()


@pytest.mark.parametrize("selection", [[], ["missing"], ["brightness", "brightness"], "brightness"])
def test_invalid_selection_stops_components(components, selection):
    configuration, scoring, model_run, preprocessing = components
    with pytest.raises((TypeError, ValueError)):
        pipeline.score_standardized_image(None, configuration, criterion_ids=selection)
    scoring.assert_not_called()
    model_run.assert_not_called()
    preprocessing.assert_not_called()


def test_non_rgb_input_is_rejected_without_conversion(components):
    configuration, scoring, _, preprocessing = components
    image = Image.new("L", (100, 100))
    try:
        with pytest.raises(ValueError, match="standardized"):
            pipeline.score_standardized_image(image, configuration, criterion_ids=["brightness"])
        assert image.getpixel((0, 0)) == 0
        preprocessing.assert_not_called()
        scoring.assert_not_called()
    finally:
        image.close()


def test_standardized_failure_does_not_close_borrowed_image(components):
    configuration, scoring, _, _ = components
    configuration[1]["brightness"].analyze.side_effect = RuntimeError("CV failed")
    image = Image.new("RGB", (100, 100))
    try:
        with pytest.raises(RuntimeError, match="CV failed"):
            pipeline.score_standardized_image(image, configuration, criterion_ids=["brightness"])
        assert image.getpixel((0, 0)) == (0, 0, 0)
        scoring.assert_not_called()
    finally:
        image.close()


@pytest.mark.parametrize("fails", [False, True])
def test_raw_wrapper_preprocesses_once_and_closes_only_owned_image(components, monkeypatch, fails):
    configuration, _, _, preprocessing = components
    raw = Image.new("RGB", (100, 100))
    standardized = raw.copy()
    preprocessing.side_effect = None
    preprocessing.return_value = standardized
    analysis = Mock(return_value=(object(), {}, {}))
    if fails:
        analysis.side_effect = RuntimeError("Analysis failed")
    monkeypatch.setattr(pipeline, "score_standardized_image", analysis)
    try:
        if fails:
            with pytest.raises(RuntimeError, match="Analysis failed"):
                pipeline.score_photo(raw, configuration, criterion_ids=["brightness"])
        else:
            assert pipeline.score_photo(raw, configuration, criterion_ids=["brightness"]) is analysis.return_value

        preprocessing.assert_called_once_with(raw, None, None)
        assert analysis.call_args.args[0] is standardized
        assert analysis.call_args.kwargs["criterion_ids"] == ["brightness"]
        with pytest.raises(ValueError, match="closed"):
            standardized.getpixel((0, 0))
        assert raw.getpixel((0, 0)) == (0, 0, 0)
    finally:
        raw.close()
        standardized.close()


def test_filtered_out_image_does_not_reach_analysis(components, monkeypatch):
    configuration, _, _, preprocessing = components
    preprocessing.side_effect = None
    preprocessing.return_value = None
    analysis = Mock()
    monkeypatch.setattr(pipeline, "score_standardized_image", analysis)
    with pytest.raises(ValueError, match="geometry"):
        pipeline.score_photo(None, configuration)
    analysis.assert_not_called()


def test_cv_stages_log_success_and_failure(components, caplog):
    configuration, _, _, _ = components
    image = Image.new("RGB", (100, 100))
    try:
        with caplog.at_level(logging.INFO, logger="brandlens.pipeline"):
            with image_logging_context("job-cv", "image-cv"):
                pipeline.score_standardized_image(
                    image, configuration, criterion_ids=["brightness"]
                )
        assert "job=job-cv image=image-cv stage=cv:brightness status=started" in caplog.text
        assert "job=job-cv image=image-cv stage=cv:brightness status=completed" in caplog.text

        caplog.clear()
        configuration[1]["brightness"].analyze.side_effect = RuntimeError(
            "private path: /secret/customer.jpg"
        )
        with caplog.at_level(logging.INFO, logger="brandlens.pipeline"):
            with image_logging_context("job-cv", "image-cv"):
                with pytest.raises(RuntimeError):
                    pipeline.score_standardized_image(
                        image, configuration, criterion_ids=["brightness"]
                    )
        assert "stage=cv:brightness status=failed" in caplog.text
        assert "error_type=RuntimeError" in caplog.text
        assert "/secret/customer.jpg" not in caplog.text
    finally:
        image.close()
@pytest.mark.regression  # AC-5: VLM failure falls back to CV-only with needs-review flag
def test_vlm_model_failure_becomes_unavailable_envelope(monkeypatch):
    """SCRUM-139: timeout/malformed VLM must not crash; tone is needs-review."""
    entry = {
        "criterion_id": "tone_approachability",
        "name": "Tone",
        "definition": "Tone fit",
        "evaluation_evidence": "visible mood",
    }
    client = Mock()
    client.judge.side_effect = ModelFailure("timeout", "request timed out", attempts=2)
    image = Image.new("RGB", (64, 64), color=(200, 180, 160))
    try:
        results = pipeline._run_vlm(image, [entry], client)
    finally:
        image.close()
    envelope = results["tone_approachability"]
    assert envelope["ok"] is False
    assert any("timeout" in err.lower() for err in envelope["errors"])


@pytest.mark.regression  # AC-5
def test_score_image_partial_when_vlm_unavailable():
    """CV still scores when the VLM envelope marks failure."""
    from brandlens.scoring import score_image

    rubric = {
        "rubric_id": "t",
        "flag_threshold": None,
        "criteria": [
            {
                "criterion_id": "exposure_brightness",
                "method": "cv",
                "weight": 0.5,
                "params": {
                    "mean_luminance_min": 40,
                    "mean_luminance_max": 215,
                    "near_black_fraction_max": 0.2,
                    "near_white_fraction_max": 0.2,
                },
                "required_measurements": [
                    "mean_luminance",
                    "near_black_fraction",
                    "near_white_fraction",
                ],
            },
            {
                "criterion_id": "tone_approachability",
                "method": "vlm",
                "weight": 0.5,
                "params": {
                    "fit_score_min": 1,
                    "fit_score_max": 5,
                    "score_mapping": "linear_1_5_to_0_100",
                },
                "required_measurements": ["label", "fit_score", "evidence"],
            },
        ],
    }
    scored = score_image(
        rubric,
        cv_results={
            "exposure_brightness": {
                "mean_luminance": 128.0,
                "near_black_fraction": 0.0,
                "near_white_fraction": 0.0,
            }
        },
        vlm_results={
            "tone_approachability": {
                "ok": False,
                "errors": ["VLM timeout: request timed out"],
            }
        },
    )
    assert scored.status == "partial"
    tone = next(c for c in scored.criteria if c.criterion_id == "tone_approachability")
    assert tone.availability == "unavailable_needs_review"
    assert tone.score is None
    assert scored.overall_score == 100.0


def test_run_vlm_sends_the_rubrics_target_tone_to_the_client():
    """The rubric's settings.target_tone is what the model is asked to judge against."""
    from brandlens.api.model_client import ModelResult
    from brandlens.vlm.validate import ParsedCriterion

    entry = {
        "criterion_id": "tone_approachability",
        "name": "Tone and approachability",
        "definition": "Tone fit",
        "evaluation_evidence": "visible mood",
        "settings": {"target_tone": "Premium, minimalist , premium"},
    }
    client = Mock()
    client.judge.return_value = ModelResult(criteria=(ParsedCriterion(
        id="B1", name="Tone and approachability", tone_label="premium",
        tone_words=("premium",), fit_score=4, evidence="A clean white room with one chair.",
    ),))
    image = Image.new("RGB", (64, 64), color=(200, 180, 160))
    try:
        results = pipeline._run_vlm(image, [entry], client)
    finally:
        image.close()
    request = client.judge.call_args.args[0]
    assert request.criteria[0].allowed_labels == ["premium", "minimalist"]
    assert results["tone_approachability"]["fit_score"] == 4


def test_run_vlm_without_a_target_tone_uses_all_recommended_tones():
    from brandlens.vlm.criteria import RECOMMENDED_TONES

    entry = {
        "criterion_id": "tone_approachability",
        "name": "Tone",
        "definition": "Tone fit",
        "evaluation_evidence": "visible mood",
    }
    client = Mock()
    client.judge.side_effect = ModelFailure("timeout", "request timed out", attempts=1)
    image = Image.new("RGB", (64, 64))
    try:
        pipeline._run_vlm(image, [entry], client)
    finally:
        image.close()
    assert client.judge.call_args.args[0].criteria[0].allowed_labels == list(RECOMMENDED_TONES)
