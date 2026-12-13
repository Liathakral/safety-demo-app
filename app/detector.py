"""Hazard detection behind a small interface.

`KeywordStubDetector` is a stand-in: it does NOT look at pixels. It reads hazards from the
file name (for example `no-helmet-gate2.jpg`) so the rest of the pipeline can be built,
tested and demoed without a trained model. To use a real model, implement `Detector`
(for example with an ONNX or YOLO model) and return it from `get_detector`.
"""

from dataclasses import dataclass
from typing import Protocol

SEVERITY_ORDER = ("low", "medium", "high", "critical")


def severity_rank(severity: str) -> int:
    """Higher is worse. Unknown values (including "none") rank below "low"."""
    return SEVERITY_ORDER.index(severity) if severity in SEVERITY_ORDER else -1


@dataclass(frozen=True)
class HazardType:
    code: str
    severity: str
    label_en: str
    label_ja: str
    keyword: str  # used only by the stub detector


@dataclass(frozen=True)
class Detection:
    code: str
    severity: str
    label_en: str
    label_ja: str
    confidence: float


HAZARD_TYPES = (
    HazardType("NO_HELMET", "high", "Worker without a helmet", "ヘルメット未着用", "no-helmet"),
    HazardType(
        "NO_HARNESS",
        "critical",
        "No fall-arrest harness at height",
        "高所作業で墜落制止用器具を未使用",
        "no-harness",
    ),
    HazardType(
        "OPEN_EDGE",
        "critical",
        "Unprotected edge or opening",
        "開口部・端部の墜落防止措置なし",
        "open-edge",
    ),
    HazardType(
        "UNDER_LOAD",
        "critical",
        "Worker under a suspended load",
        "吊り荷の下に作業員",
        "under-load",
    ),
    HazardType("CLUTTERED_PATH", "medium", "Cluttered walkway", "通路に資材が散乱", "cluttered"),
)


class Detector(Protocol):
    def detect(self, image_bytes: bytes, filename: str) -> list[Detection]: ...


class KeywordStubDetector:
    """Finds hazards by keyword in the file name. Deterministic, so it is easy to test."""

    confidence = 0.9

    def detect(self, image_bytes: bytes, filename: str) -> list[Detection]:
        name = filename.lower().replace("_", "-").replace(" ", "-")
        return [
            Detection(h.code, h.severity, h.label_en, h.label_ja, self.confidence)
            for h in HAZARD_TYPES
            if h.keyword in name
        ]


def get_detector(name: str = "stub") -> Detector:
    if name == "stub":
        return KeywordStubDetector()
    raise ValueError(f"Unknown detector: {name!r}")
