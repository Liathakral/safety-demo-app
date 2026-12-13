import pytest

from app.detector import KeywordStubDetector, get_detector, severity_rank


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
