import io

import pytest
from PIL import Image

from app.detector import (
    HAZARD_PROMPTS,
    ClipHazardVerifier,
    Detection,
    KeywordStubDetector,
    OwlV2Detector,
    get_detector,
    severity_rank,
)


def codes(filename: str) -> set[str]:
    return {d.code for d in KeywordStubDetector().detect(b"", filename)}


def test_clean_file_name_has_no_findings():
    assert codes("clear-site-1.jpg") == set()


def test_single_hazard_is_found_with_japanese_label():
    [d] = KeywordStubDetector().detect(b"", "no-helmet-gate2.jpg")
    assert d.code == "NO_HELMET"
    assert d.severity == "high"
    assert d.label_ja == "ヘルメット未着用"


def test_multiple_hazards_in_one_name():
    assert codes("no-harness-under-load-crane3.jpg") == {"NO_HARNESS", "UNDER_LOAD"}


@pytest.mark.parametrize("name", ["No_Helmet_Gate2.JPG", "NO HELMET gate.png", "no-helmet.jpg"])
def test_matching_ignores_case_underscores_and_spaces(name):
    assert codes(name) == {"NO_HELMET"}


def test_severity_ranking():
    assert severity_rank("critical") > severity_rank("high") > severity_rank("medium")
    assert severity_rank("low") > severity_rank("none")
    assert severity_rank("nonsense") == -1


def test_get_detector_rejects_unknown_name():
    with pytest.raises(ValueError):
        get_detector("magic")


def png_bytes():
    output = io.BytesIO()
    Image.new("RGB", (100, 80), "white").save(output, format="PNG")
    return output.getvalue()


def test_owlv2_uses_image_pixels_and_returns_normalized_boxes():
    prompt = next(item for item in HAZARD_PROMPTS if item.code == "NO_HELMET")

    class FakePipeline:
        def __init__(self):
            self.kwargs = None

        def __call__(self, image, **kwargs):
            self.kwargs = kwargs
            assert image.size == (100, 80)
            return [
                {
                    "label": prompt.prompt,
                    "score": 0.82,
                    "box": {"xmin": 10, "ymin": 8, "xmax": 70, "ymax": 72},
                }
            ]

    fake = FakePipeline()

    class FakeVerifier:
        def verify(self, image, detection):
            return "uncertain", 0.5, "Test requires human review."

    detector = OwlV2Detector(detector_pipeline=fake, verifier=FakeVerifier())
    [finding] = detector.detect(png_bytes(), "this-filename-must-not-control-detection.jpg")

    assert finding.code == "NO_HELMET"
    assert finding.confidence == pytest.approx(0.82)
    assert finding.verification_status == "uncertain"
    assert finding.box == {"x_min": 0.1, "y_min": 0.1, "x_max": 0.7, "y_max": 0.9}
    assert fake.kwargs["candidate_labels"] == [item.prompt for item in HAZARD_PROMPTS]


def test_owlv2_filters_low_confidence_and_keeps_best_per_hazard():
    prompt = next(item for item in HAZARD_PROMPTS if item.code == "OPEN_EDGE")

    class FakePipeline:
        def __call__(self, image, **kwargs):
            return [
                {
                    "label": prompt.prompt,
                    "score": 0.12,
                    "box": {"xmin": 0, "ymin": 0, "xmax": 5, "ymax": 5},
                },
                {
                    "label": prompt.prompt,
                    "score": 0.4,
                    "box": {"xmin": 1, "ymin": 2, "xmax": 30, "ymax": 40},
                },
                {
                    "label": prompt.prompt,
                    "score": 0.7,
                    "box": {"xmin": 5, "ymin": 6, "xmax": 60, "ymax": 70},
                },
            ]

    class FakeVerifier:
        def verify(self, image, detection):
            return "supported", 0.8, "Test visual match."

    detector = OwlV2Detector(
        threshold=0.15,
        detector_pipeline=FakePipeline(),
        verifier=FakeVerifier(),
    )
    [finding] = detector.detect(png_bytes(), "ordinary-photo.png")
    assert finding.code == "OPEN_EDGE"
    assert finding.confidence == pytest.approx(0.7)


def test_owlv2_rejects_invalid_threshold():
    with pytest.raises(ValueError):
        OwlV2Detector(threshold=1.0)




def test_clip_verifier_marks_hazard_when_hazard_description_wins():
    prompts = ClipHazardVerifier.PROMPTS["UNDER_LOAD"]

    class FakePipeline:
        def __call__(self, image, candidate_labels):
            assert image.size == (100, 80)
            assert candidate_labels == list(prompts)
            return [
                {"label": prompts[1], "score": 0.78},
                {"label": prompts[0], "score": 0.22},
            ]

    verifier = ClipHazardVerifier(verifier_pipeline=FakePipeline())
    status, score, note = verifier.verify(
        Image.new("RGB", (100, 80), "white"),
        Detection(
            "UNDER_LOAD", "critical", "Under load", "吊り荷", 0.7,
            {"x_min": 0.1, "y_min": 0.1, "x_max": 0.7, "y_max": 0.9},
        ),
    )
    assert status == "supported"
    assert score == pytest.approx(0.78)
    assert "matches" in note
