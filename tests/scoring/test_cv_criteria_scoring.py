"""Behavioral checks for criterion-owned CV scoring and scorer compatibility."""

import numpy as np
import pytest

from brandlens.cv.criteria.brightness_criterion import BrightnessCriterion
from brandlens.cv.criteria.color_palette_criterion import ColorPaletteCriterion
from brandlens.cv.criteria.contrast_criterion import ContrastCriterion
from brandlens.cv.criteria.subject_framing_criterion import SubjectFramingCriterion
from brandlens.cv.criteria.subject_sharpness_criterion import SubjectSharpnessCriterion
from brandlens.cv.criterion_base import CriterionBase
from brandlens.cv.registry import CV_REGISTRY
from brandlens.scoring import explain_criterion, score_image
from brandlens.scoring_common import RuleOutcome, _score_thresholds, score_result

BRIGHTNESS = {
    "mean_luminance": 40.0,
    "near_black_fraction": 0.2,
    "near_white_fraction": 0.0,
}
BRIGHTNESS_PARAMS = {
    "mean_luminance_min": 40,
    "mean_luminance_max": 215,
    "near_black_fraction_max": 0.2,
    "near_white_fraction_max": 0.2,
}


@pytest.mark.parametrize(
    ("criterion", "measurements", "params", "outside", "comparison_count"),
    [
        (BrightnessCriterion, BRIGHTNESS, BRIGHTNESS_PARAMS, {"mean_luminance": 39.99}, 4),
        (
            ContrastCriterion,
            {"luminance_std": 20, "p5_p95_range": 50,
             "near_black_fraction": 0, "near_white_fraction": 0},
            {"luminance_std_min": 20, "luminance_std_max": 90,
             "p5_p95_range_min": 50, "p5_p95_range_max": 240,
             "near_black_fraction_max": 0.2, "near_white_fraction_max": 0.2},
            {"p5_p95_range": 49.99},
            6,
        ),
        (
            ColorPaletteCriterion,
            {"palette_distance": 40},
            {"palette_distance_max": 40},
            {"palette_distance": 40.01},
            1,
        ),
        (
            SubjectFramingCriterion,
            {"center_distance": 0.3, "nearest_thirds_distance": 0.1,
             "left_margin": 0.02, "right_margin": 0.3,
             "top_margin": 0.2, "bottom_margin": 0.2},
            {"center_distance_max": 0.15, "nearest_thirds_distance_max": 0.1,
             "edge_margin_min": 0.02},
            {"nearest_thirds_distance": 0.1001},
            3,
        ),
        (
            SubjectSharpnessCriterion,
            {"subject_laplacian_variance": 100, "detail_emphasis_index": 0.2},
            {"subject_laplacian_variance_min": 100, "detail_emphasis_index_min": 0.2},
            {"detail_emphasis_index": 0.1999},
            2,
        ),
    ],
)
def test_each_criterion_passes_at_the_boundary_and_fails_just_outside(
    criterion, measurements, params, outside, comparison_count,
):
    passed = criterion.score(measurements, params)
    failed = criterion.score({**measurements, **outside}, params)

    assert passed.score == 100.0 and passed.reasons == ()
    assert failed.score == 0.0 and failed.reasons
    assert len(passed.evidence) == len(failed.evidence) == comparison_count


def test_missing_threshold_is_unavailable_not_a_failure():
    outcome = BrightnessCriterion.score(BRIGHTNESS, {})
    assert isinstance(outcome, str)
    assert "threshold" in outcome.lower()


def _rubric(criterion_id="exposure_brightness"):
    # A direct scorer call can use a minimal rubric without implementation_id.
    return {
        "rubric_id": "test",
        "criteria": [{
            "criterion_id": criterion_id,
            "method": "cv",
            "weight": 1.0,
            "params": BRIGHTNESS_PARAMS,
            "required_measurements": ["mean_luminance"],
        }],
    }


@pytest.mark.parametrize(
    ("actual", "minimum", "expected"),
    [
        (np.float64(39.999999), 40, "mean_luminance 39.999999 >= mean_luminance_min 40"),
        (40, np.float64(40.000001), "mean_luminance 40 >= mean_luminance_min 40.000001"),
        (np.float32(40), 40.0000001, "mean_luminance 40.0 >= mean_luminance_min 40.0000001"),
    ],
)
def test_score_image_formats_numpy_bounds_for_technical_details(actual, minimum, expected):
    rubric = _rubric()
    rubric["criteria"][0]["params"] = {**BRIGHTNESS_PARAMS, "mean_luminance_min": minimum}
    measurements = {**BRIGHTNESS, "mean_luminance": actual}

    result = score_image(rubric, cv_results={"exposure_brightness": measurements})

    row = result.criteria[0]
    assert result.overall_score == row.score == 0.0
    assert expected in row.evidence
    assert row.reasons == (expected,)


@pytest.mark.parametrize(
    ("actual", "minimum", "expected"),
    [(np.float32(42.25), np.int64(40), 100.0), (np.int64(39), np.float32(40.5), 0.0)],
)
def test_score_image_accepts_numpy_numeric_scalars(actual, minimum, expected):
    rubric = _rubric()
    rubric["criteria"][0]["params"] = {**BRIGHTNESS_PARAMS, "mean_luminance_min": minimum}
    measurements = {**BRIGHTNESS, "mean_luminance": actual}

    result = score_image(rubric, cv_results={"exposure_brightness": measurements})

    assert result.criteria[0].availability == "ok"
    assert result.overall_score == result.criteria[0].score == expected


@pytest.mark.parametrize(
    "actual", [np.float32("nan"), np.bool_(True), np.array(40), np.timedelta64(40, "ns")]
)
def test_score_image_reviews_invalid_numpy_measurements(actual):
    measurements = {**BRIGHTNESS, "mean_luminance": actual}

    result = score_image(_rubric(), cv_results={"exposure_brightness": measurements})

    row = result.criteria[0]
    assert row.score is None
    assert row.availability == "unavailable_needs_review"
    assert row.reasons == ("Missing or invalid measurement mean_luminance.",)


def test_score_image_displays_the_same_reading_for_both_brightness_bounds():
    measurements = {**BRIGHTNESS, "mean_luminance": np.float64(215.000001)}

    result = score_image(_rubric(), cv_results={"exposure_brightness": measurements})

    row = result.criteria[0]
    assert result.overall_score == row.score == 0.0
    assert row.evidence[:2] == (
        "mean_luminance 215.000001 >= mean_luminance_min 40",
        "mean_luminance 215.000001 <= mean_luminance_max 215",
    )
    assert row.reasons == (row.evidence[1],)


def test_selected_implementation_scores_its_own_measurements():
    class AlternativeBrightness(BrightnessCriterion):
        def score(self, measurements, params):
            assert measurements == BRIGHTNESS
            assert params == BRIGHTNESS_PARAMS
            return RuleOutcome(35.0, "ok", "alternative", (), ("custom evidence",))

    result = score_image(
        _rubric(),
        cv_results={"exposure_brightness": BRIGHTNESS},
        cv_criteria={"exposure_brightness": AlternativeBrightness()},
    )
    assert result.overall_score == 35.0
    assert result.criteria[0].rule_id == "alternative"
    assert result.criteria[0].evidence == ("custom evidence",)


def test_custom_implementation_id_requires_its_configured_scorer():
    class StudioBrightness(BrightnessCriterion):
        implementation_id = "studio_brightness"

        @staticmethod
        def score(measurements, params):
            return False

    rubric = _rubric()
    rubric["criteria"][0]["implementation_id"] = StudioBrightness.implementation_id
    cv_results = {"exposure_brightness": BRIGHTNESS}
    configured = score_image(
        rubric, cv_results=cv_results, cv_criteria={"exposure_brightness": StudioBrightness()}
    )
    assert configured.overall_score == 0.0

    direct = score_image(rubric, cv_results=cv_results)
    assert direct.overall_score is None
    assert direct.criteria[0].availability == "unavailable_needs_review"
    assert StudioBrightness.implementation_id in direct.criteria[0].reasons[0]


@pytest.mark.parametrize("cv_results", [{"exposure_brightness": BRIGHTNESS}, {}])
def test_score_image_rejects_a_supplied_implementation_with_the_wrong_id(cv_results):
    rubric = _rubric()
    rubric["criteria"][0]["implementation_id"] = "studio_brightness"

    with pytest.raises(ValueError, match="pillow_grayscale_brightness.*studio_brightness"):
        score_image(
            rubric, cv_results=cv_results,
            cv_criteria={"exposure_brightness": BrightnessCriterion()},
        )


@pytest.mark.parametrize("implementation_id", [None, "", 42])
def test_invalid_explicit_implementation_id_cannot_trigger_legacy_fallback(implementation_id):
    rubric = _rubric()
    rubric["criteria"][0]["implementation_id"] = implementation_id

    with pytest.raises(ValueError, match="implementation_id must be a nonempty string"):
        score_image(rubric, cv_results={"exposure_brightness": BRIGHTNESS})


@pytest.mark.parametrize(
    "implementation_id", [ContrastCriterion.implementation_id, "misregistered_brightness"]
)
def test_incompatible_registered_implementation_needs_review(implementation_id, monkeypatch):
    monkeypatch.setitem(CV_REGISTRY, "misregistered_brightness", BrightnessCriterion)
    rubric = _rubric()
    rubric["criteria"][0]["implementation_id"] = implementation_id
    result = score_image(rubric, cv_results={"exposure_brightness": BRIGHTNESS})

    assert result.criteria[0].availability == "unavailable_needs_review"
    assert implementation_id in result.criteria[0].reasons[0]


def test_direct_calls_and_legacy_measurement_only_classes_use_builtin_rule():
    class LegacyBrightness(CriterionBase):
        criterion_id = "exposure_brightness"

        def analyze(self, data):
            return {}

    for criteria in (None, {"exposure_brightness": LegacyBrightness()}):
        result = score_image(
            _rubric(), cv_results={"exposure_brightness": BRIGHTNESS}, cv_criteria=criteria
        )
        assert result.criteria[0].score == 100.0
        assert result.criteria[0].rule_id == "pass_fail_thresholds"


def test_unknown_rule_can_be_scored_by_a_supplied_criterion():
    class CustomCriterion:
        criterion_id = "custom_cv"

        def score(self, measurements, params):
            return RuleOutcome(75.0, "ok", "custom_rule", (), ("custom",))

    result = score_image(
        _rubric("custom_cv"), cv_results={"custom_cv": BRIGHTNESS},
        cv_criteria={"custom_cv": CustomCriterion()},
    )
    assert result.overall_score == 75.0
    missing = score_image(_rubric("custom_cv"), cv_results={"custom_cv": BRIGHTNESS})
    assert missing.criteria[0].availability == "unavailable_needs_review"


def test_criterion_is_not_called_for_unavailable_measurements():
    class MustNotScore:
        criterion_id = "exposure_brightness"

        def score(self, measurements, params):
            raise AssertionError("Unavailable measurements must not be scored")

    result = score_image(
        _rubric(),
        cv_results={"exposure_brightness": {
            "status": "unavailable_needs_review", "measurements": {}, "reasons": ["missing"]
        }},
        cv_criteria={"exposure_brightness": MustNotScore()},
    )
    assert result.criteria[0].score is None
    assert result.criteria[0].reasons == ("missing",)


def test_rejects_mismatched_or_invalid_score_implementations():
    class WrongId:
        criterion_id = "contrast"

    with pytest.raises(ValueError, match="does not match"):
        score_image(
            _rubric(), cv_results={"exposure_brightness": BRIGHTNESS},
            cv_criteria={"exposure_brightness": WrongId()},
        )

    class BadOutcome:
        criterion_id = "exposure_brightness"

        def score(self, measurements, params):
            return {}

    with pytest.raises(TypeError, match="must return a bool"):
        score_image(
            _rubric(), cv_results={"exposure_brightness": BRIGHTNESS},
            cv_criteria={"exposure_brightness": BadOutcome()},
        )


@pytest.mark.parametrize(
    ("value", "expected", "rule_id"),
    [(True, 100.0, "pass_fail_thresholds"),
     (False, 0.0, "pass_fail_thresholds"),
     (0, 0.0, "direct_score"),
     (1, 1.0, "direct_score"),
     (72.5, 72.5, "direct_score"),
     (np.bool_(True), 100.0, "pass_fail_thresholds"),
     (np.bool_(False), 0.0, "pass_fail_thresholds"),
     (np.float32(37.5), 37.5, "direct_score"),
     (np.int64(1), 1.0, "direct_score"),
     (100, 100.0, "direct_score")],
)
def test_new_criteria_can_return_pass_fail_or_a_direct_score(value, expected, rule_id):
    class SimpleCriterion:
        criterion_id = "custom_cv"

        def score(self, measurements, params):
            return value

    result = score_image(
        _rubric("custom_cv"), cv_results={"custom_cv": BRIGHTNESS},
        cv_criteria={"custom_cv": SimpleCriterion()},
    )
    assert result.overall_score == expected
    assert result.criteria[0].rule_id == rule_id
    assert result.criteria[0].availability == "ok"


def test_none_is_unavailable_instead_of_a_failed_score():
    class MissingCriterion:
        criterion_id = "custom_cv"

        def score(self, measurements, params):
            return None

    result = score_image(
        _rubric("custom_cv"), cv_results={"custom_cv": BRIGHTNESS},
        cv_criteria={"custom_cv": MissingCriterion()},
    )
    assert result.criteria[0].score is None
    assert result.criteria[0].availability == "unavailable_needs_review"
    assert result.status == "failed"


@pytest.mark.parametrize("message", ["No subject was detected.", "Palette limit is missing."])
def test_review_message_is_kept_and_is_not_a_failing_score(message):
    class ReviewCriterion:
        criterion_id = "custom_cv"

        def score(self, measurements, params):
            return message

    result = score_image(
        _rubric("custom_cv"), cv_results={"custom_cv": BRIGHTNESS},
        cv_criteria={"custom_cv": ReviewCriterion()},
    )
    row = result.criteria[0]
    assert row.score is None
    assert row.availability == "unavailable_needs_review"
    assert row.reasons == (message,)
    assert row.weight == 0


def test_review_message_keeps_other_criteria_available_and_reweights():
    class ReviewCriterion:
        criterion_id = "custom_cv"

        def score(self, measurements, params):
            return "No usable measurement."

    rubric = _rubric()
    rubric["criteria"][0]["weight"] = 0.5
    other = _rubric("custom_cv")["criteria"][0]
    other["weight"] = 0.5
    rubric["criteria"].append(other)
    result = score_image(
        rubric,
        cv_results={"exposure_brightness": BRIGHTNESS, "custom_cv": BRIGHTNESS},
        cv_criteria={"custom_cv": ReviewCriterion()},
    )
    assert result.status == "partial"
    assert result.overall_score == 100
    assert [row.weight for row in result.criteria] == [1.0, 0.0]
    assert result.criteria[1].reasons == ("No usable measurement.",)


@pytest.mark.parametrize("value, expected", [(False, 0.0), (True, 100.0), (0, 0.0), (72.5, 72.5)])
def test_optional_score_explanation_is_preserved(value, expected):
    class ExplainedCriterion:
        criterion_id = "custom_cv"

        def score(self, measurements, params):
            return value, "Example explanation."

    result = score_image(
        _rubric("custom_cv"), cv_results={"custom_cv": BRIGHTNESS},
        cv_criteria={"custom_cv": ExplainedCriterion()},
    )
    row = result.criteria[0]
    assert row.score == expected
    assert row.evidence == ("Example explanation.",)
    if value is False:
        assert row.reasons == ("Example explanation.",)
    if row.rule_id == "direct_score":
        assert f"score {expected:.0f}/100" in explain_criterion(row)
        assert "Example explanation." in explain_criterion(row)


@pytest.mark.parametrize("value", [(False,), (False, None), (False, ""), ("fail", "reason")])
def test_invalid_explained_results_raise_type_error(value):
    class InvalidCriterion:
        criterion_id = "custom_cv"

        def score(self, measurements, params):
            return value

    with pytest.raises(TypeError):
        score_image(
            _rubric("custom_cv"), cv_results={"custom_cv": BRIGHTNESS},
            cv_criteria={"custom_cv": InvalidCriterion()},
        )


def test_missing_inputs_take_precedence_over_an_earlier_failed_check():
    # An incomplete criterion needs review even if another measurement would fail.
    measurements = {"mean_luminance": 5, "near_black_fraction": 0.1}
    outcome = BrightnessCriterion.score(measurements, BRIGHTNESS_PARAMS)
    assert isinstance(outcome, str)
    assert "near_white_fraction" in outcome


@pytest.mark.parametrize(("minimum", "maximum"), [(40, 39), (40.0000001, np.float32(40))])
def test_reversed_brightness_bounds_need_review(minimum, maximum):
    rubric = _rubric()
    rubric["criteria"][0]["params"] = {
        **BRIGHTNESS_PARAMS,
        "mean_luminance_min": minimum,
        "mean_luminance_max": maximum,
    }
    result = score_image(rubric, cv_results={"exposure_brightness": BRIGHTNESS})

    assert result.criteria[0].availability == "unavailable_needs_review"
    assert result.criteria[0].score is None
    assert "must be less than or equal to" in result.criteria[0].reasons[0]


def test_reversed_contrast_bounds_need_review_even_when_another_check_fails():
    outcome = ContrastCriterion.score(
        {"luminance_std": 10, "p5_p95_range": 50,
         "near_black_fraction": 0.0, "near_white_fraction": 0.0},
        {"luminance_std_min": 20, "luminance_std_max": 90,
         "p5_p95_range_min": 50, "p5_p95_range_max": 49,
         "near_black_fraction_max": 0.2, "near_white_fraction_max": 0.2},
    )

    assert isinstance(outcome, str)
    assert "p5_p95_range_max" in outcome


def test_invalid_palette_threshold_is_a_review_message():
    for maximum in (0, -1, True, "bad", float("nan"), float("inf"), 10**400):
        outcome = ColorPaletteCriterion.score(
            {"palette_distance": 5}, {"palette_distance_max": maximum}
        )
        assert isinstance(outcome, str)
        assert "palette_distance_max" in outcome


@pytest.mark.parametrize(("distance", "score"), [(40, 100.0), (45, 0.0)])
def test_palette_applies_the_distance_limit_with_a_stale_mapping_field(distance, score):
    measurements = {"palette_distance": distance}
    params = {"palette_distance_max": 40}
    expected = ColorPaletteCriterion.score(measurements, params)
    scored = ColorPaletteCriterion.score(
        measurements, {**params, "score_mapping": "stale_palette_mapping"}
    )

    assert scored == expected
    assert scored.score == score


def test_framing_checks_either_position_and_the_optional_margin():
    params = {"center_distance_max": 0.15, "nearest_thirds_distance_max": 0.10,
              "edge_margin_min": 0.02}
    measurements = {"center_distance": 0.3, "nearest_thirds_distance": 0.05,
                    "edge_margin_min": 0.03}
    passed = SubjectFramingCriterion.score(measurements, params)
    assert passed.score == 100.0
    assert passed.evidence == (
        "center_offset 0.3 <= center_offset_max 0.15",
        "thirds_offset 0.05 <= thirds_offset_max 0.1",
        "edge_margin_min 0.03 >= params.edge_margin_min 0.02",
    )
    centered = SubjectFramingCriterion.score(
        {**measurements, "center_distance": 0.15, "nearest_thirds_distance": 0.2}, params
    )
    assert centered.score == 100.0
    too_close = SubjectFramingCriterion.score({**measurements, "edge_margin_min": 0.01}, params)
    outside = SubjectFramingCriterion.score({**measurements, "nearest_thirds_distance": 0.2}, params)
    assert too_close.score == outside.score == 0.0
    assert isinstance(SubjectFramingCriterion.score({**measurements, "edge_margin_min": None}, params), str)


@pytest.mark.parametrize("margin", [None, float("nan")])
def test_framing_needs_all_native_margins_when_the_edge_limit_is_set(margin):
    params = {"center_distance_max": 0.15, "edge_margin_min": 0.02}
    measurements = {"center_distance": 0.1, "left_margin": 0.01,
                    "right_margin": 0.3, "top_margin": 0.2}
    if margin is not None:
        measurements["bottom_margin"] = margin

    outcome = SubjectFramingCriterion.score(measurements, params)
    assert isinstance(outcome, str)
    assert "edge_margin_min" in outcome


def test_sharpness_only_sends_failed_intentional_motion_for_review():
    params = {"subject_laplacian_variance_min": 100,
              "intentional_motion_policy": "needs_review_not_automatic_fail"}
    assert SubjectSharpnessCriterion.score(
        {"subject_laplacian_variance": 120, "intentional_motion": True}, params
    ).score == 100.0
    review = SubjectSharpnessCriterion.score(
        {"subject_laplacian_variance": 50, "intentional_motion": True}, params
    )
    assert isinstance(review, str)
    assert "intentional_motion" in review
    assert SubjectSharpnessCriterion.score({"subject_laplacian_variance": 50}, params).score == 0.0
    invalid_motion = SubjectSharpnessCriterion.score(
        {"subject_laplacian_variance": 50, "intentional_motion": "true"}, params
    )
    assert isinstance(invalid_motion, str)
    assert "intentional_motion" in invalid_motion


@pytest.mark.parametrize("value", [-1, 101, float("nan"), float("inf"), 10**400])
def test_direct_scores_must_be_finite_and_between_zero_and_one_hundred(value):
    class InvalidScore:
        criterion_id = "custom_cv"

        def score(self, measurements, params):
            return value

    with pytest.raises(ValueError, match="between 0 and 100"):
        score_image(
            _rubric("custom_cv"), cv_results={"custom_cv": BRIGHTNESS},
            cv_criteria={"custom_cv": InvalidScore()},
        )


@pytest.mark.parametrize(
    ("score", "availability", "error", "message"),
    [
        (125.0, "ok", ValueError, "between 0 and 100"),
        (float("nan"), "ok", ValueError, "between 0 and 100"),
        (None, "ok", TypeError, "between 0 and 100"),
        (True, "ok", TypeError, "between 0 and 100"),
        (0.0, "unavailable_needs_review", ValueError, "null score"),
        (None, "unexpected_status", ValueError, "unavailable_needs_review"),
    ],
)
def test_detailed_outcomes_cannot_bypass_score_and_availability_validation(
    score, availability, error, message,
):
    class CustomCriterion:
        def score(self, measurements, params):
            return RuleOutcome(score, availability, "custom_rule", (), ())

    with pytest.raises(error, match=message):
        score_image(
            _rubric("custom_cv"), cv_results={"custom_cv": BRIGHTNESS},
            cv_criteria={"custom_cv": CustomCriterion()},
        )


def test_all_passing_weighted_scores_stay_within_api_limits():
    rubric = _rubric()
    brightness = rubric["criteria"][0]
    brightness["weight"] = 0.01
    rubric["criteria"].append({**brightness, "criterion_id": "other_cv", "weight": 0.07})

    class OtherCriterion:
        def score(self, measurements, params):
            return 100

    result = score_image(
        rubric,
        cv_results={"exposure_brightness": BRIGHTNESS, "other_cv": BRIGHTNESS},
        cv_criteria={"other_cv": OtherCriterion()},
    )

    assert result.overall_score == 100.0


def test_pass_fail_helper_can_provide_an_explanation():
    failed = score_result(False, evidence="Too far from the palette.")
    assert failed.score == 0
    assert failed.evidence == ("Too far from the palette.",)
    assert failed.reasons == ("Too far from the palette.",)
    direct = score_result(75, evidence="Mostly aligned.")
    assert direct.score == 75
    assert direct.evidence == ("Mostly aligned.",)


@pytest.mark.parametrize(
    ("bounds", "error"),
    [
        ((), "At least one threshold is required"),
        ((("mean_luminance", ">", "mean_luminance_min"),), "Unsupported threshold operator"),
    ],
)
def test_threshold_scoring_rejects_invalid_bound_declarations(bounds, error):
    with pytest.raises(ValueError, match=error):
        _score_thresholds(BRIGHTNESS, BRIGHTNESS_PARAMS, bounds)


def test_registering_a_new_criterion_once_is_enough_for_direct_scoring(monkeypatch):
    class AddedCriterion:
        criterion_id = "custom_cv"
        implementation_id = "custom_cv_v1"

        @staticmethod
        def score(measurements, params):
            return True

    monkeypatch.setitem(CV_REGISTRY, AddedCriterion.implementation_id, AddedCriterion)
    # This older direct caller supplies no implementation_id or CV object.
    result = score_image(_rubric("custom_cv"), cv_results={"custom_cv": BRIGHTNESS})
    assert result.overall_score == 100


def test_fallback_uses_selected_implementation_if_multiple_are_registered(monkeypatch):
    class OtherBrightness:
        criterion_id = "exposure_brightness"
        implementation_id = "other_brightness"

        @staticmethod
        def score(measurements, params):
            return 37

    monkeypatch.setitem(CV_REGISTRY, OtherBrightness.implementation_id, OtherBrightness)
    rubric = _rubric()
    rubric["criteria"][0]["implementation_id"] = OtherBrightness.implementation_id
    result = score_image(rubric, cv_results={"exposure_brightness": BRIGHTNESS})
    assert result.overall_score == 37
    rubric["criteria"][0].pop("implementation_id")
    ambiguous = score_image(rubric, cv_results={"exposure_brightness": BRIGHTNESS})
    assert ambiguous.criteria[0].availability == "unavailable_needs_review"


def test_direct_call_supports_registered_instance_scoring_method(monkeypatch):
    class ConfiguredCriterion:
        criterion_id = "custom_cv"
        implementation_id = "configured_cv"

        def __init__(self, settings):
            self.settings = settings

        def score(self, measurements, params):
            return self.settings["example_score"]

    monkeypatch.setitem(CV_REGISTRY, ConfiguredCriterion.implementation_id, ConfiguredCriterion)
    rubric = _rubric("custom_cv")
    rubric["criteria"][0]["implementation_id"] = ConfiguredCriterion.implementation_id
    rubric["criteria"][0]["settings"] = {"example_score": 23}
    result = score_image(rubric, cv_results={"custom_cv": BRIGHTNESS})
    assert result.overall_score == 23


def test_measurement_only_class_can_use_an_unambiguous_scorer_for_a_legacy_rubric(monkeypatch):
    class LegacyBrightness(CriterionBase):
        criterion_id = "exposure_brightness"
        implementation_id = "legacy_brightness"

        def analyze(self, data):
            return {}

    monkeypatch.setitem(CV_REGISTRY, LegacyBrightness.implementation_id, LegacyBrightness)
    rubric = _rubric()
    result = score_image(
        rubric, cv_results={"exposure_brightness": BRIGHTNESS},
        cv_criteria={"exposure_brightness": LegacyBrightness()},
    )
    assert result.overall_score == 100

    rubric["criteria"][0]["implementation_id"] = LegacyBrightness.implementation_id
    explicit = score_image(
        rubric, cv_results={"exposure_brightness": BRIGHTNESS},
        cv_criteria={"exposure_brightness": LegacyBrightness()},
    )
    assert explicit.criteria[0].availability == "unavailable_needs_review"
    assert LegacyBrightness.implementation_id in explicit.criteria[0].reasons[0]


def test_palette_explanation_does_not_hide_a_failure_near_the_boundary():
    outcome = ColorPaletteCriterion.score(
        {"palette_distance": 40.00001}, {"palette_distance_max": 40}
    )
    assert outcome.score == 0.0
    assert outcome.evidence == ("palette_distance 40.00001 <= palette_distance_max 40.0",)
    assert outcome.reasons == outcome.evidence
