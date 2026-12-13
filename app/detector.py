"""Image-based construction hazard detection.

The default Docker detector uses OWLv2 open-vocabulary object detection. It examines image
pixels and proposes regions matching safety-related text prompts. These are *potential*
hazards, not verified violations: absence of PPE and site context are difficult to infer from
a single image. KeywordStubDetector remains available for deterministic tests and demos.
"""

import io
from dataclasses import dataclass
from threading import Lock
from typing import Any, Protocol

from PIL import Image

SEVERITY_ORDER = ("low", "medium", "high", "critical")
MODEL_ID = "google/owlv2-base-patch16-ensemble"


def severity_rank(severity: str) -> int:
    """Higher is worse. Unknown values (including "none") rank below "low"."""
    return SEVERITY_ORDER.index(severity) if severity in SEVERITY_ORDER else -1


@dataclass(frozen=True)
class Detection:
    code: str
    severity: str
    label_en: str
    label_ja: str
    confidence: float
    box: dict[str, float] | None = None
    verification_status: str = "not_run"
    verification_score: float | None = None
    verification_note: str = "No secondary verification was run."


class Detector(Protocol):
    def detect(self, image_bytes: bytes, filename: str) -> list[Detection]: ...


@dataclass(frozen=True)
class HazardPrompt:
    code: str
    severity: str
    prompt: str
    label_en: str
    label_ja: str


HAZARD_PROMPTS = (
    HazardPrompt(
        "NO_HELMET",
        "high",
        "a construction worker without a hard hat",
        "Possible worker without a hard hat",
        "ヘルメット未着用の可能性",
    ),
    HazardPrompt(
        "NO_VEST",
        "high",
        "a construction worker without a high visibility safety vest",
        "Possible worker without a high-visibility vest",
        "安全ベスト未着用の可能性",
    ),
    HazardPrompt(
        "NO_HARNESS",
        "critical",
        "a construction worker at height without a fall protection safety harness",
        "Possible missing fall-protection harness",
        "墜落制止用器具未使用の可能性",
    ),
    HazardPrompt(
        "UNDER_LOAD",
        "critical",
        "a construction worker standing under a suspended load",
        "Worker potentially under a suspended load",
        "吊り荷の下に作業員がいる可能性",
    ),
    HazardPrompt(
        "OPEN_EDGE",
        "critical",
        "an unprotected edge or floor opening at a construction site",
        "Potential unprotected edge or opening",
        "開口部・端部に防護措置がない可能性",
    ),
    HazardPrompt(
        "CLUTTERED_PATH",
        "medium",
        "debris and materials blocking a construction walkway",
        "Potentially obstructed walkway",
        "通路が資材などで塞がれている可能性",
    ),
)


class KeywordStubDetector:
    """Find hazards by filename keyword. Only for tests and deterministic demonstrations."""

    confidence = 0.9
    _items = (
        ("NO_HELMET", "high", "Worker without a helmet", "ヘルメット未着用", "no-helmet"),
        (
            "NO_HARNESS",
            "critical",
            "No fall-arrest harness at height",
            "高所作業で墜落制止用器具を未使用",
            "no-harness",
        ),
        (
            "OPEN_EDGE",
            "critical",
            "Unprotected edge or opening",
            "開口部・端部の墜落防止措置なし",
            "open-edge",
        ),
        (
            "UNDER_LOAD",
            "critical",
            "Worker under a suspended load",
            "吊り荷の下に作業員",
            "under-load",
        ),
        ("CLUTTERED_PATH", "medium", "Cluttered walkway", "通路に資材が散乱", "cluttered"),
    )

    def detect(self, image_bytes: bytes, filename: str) -> list[Detection]:
        name = filename.lower().replace("_", "-").replace(" ", "-")
        return [
            Detection(code, severity, label_en, label_ja, self.confidence)
            for code, severity, label_en, label_ja, keyword in self._items
            if keyword in name
        ]


class ClipHazardVerifier:
    """Second-stage CLIP image/text comparison over each OWLv2 candidate crop.

    This is a visual consistency check, not a safety certification or calibrated probability.
    """

    MODEL_ID = "openai/clip-vit-base-patch32"
    PROMPTS = {
        "NO_HELMET": (
            "a construction worker visibly wearing a hard hat",
            "a construction worker visibly not wearing a hard hat",
        ),
        "NO_VEST": (
            "a construction worker wearing a high visibility safety vest",
            "a construction worker not wearing a high visibility safety vest",
        ),
        "NO_HARNESS": (
            "a worker at height wearing a fall protection harness",
            "a worker at height without a fall protection harness",
        ),
        "UNDER_LOAD": (
            "a worker standing clear of any suspended load",
            "a worker standing directly beneath a suspended load",
        ),
        "OPEN_EDGE": (
            "a construction edge protected by guardrails or barriers",
            "an unprotected construction edge or floor opening",
        ),
        "CLUTTERED_PATH": (
            "a clear unobstructed construction walkway",
            "a construction walkway blocked by debris and materials",
        ),
    }

    def __init__(self, verifier_pipeline: Any | None = None, threshold: float = 0.60):
        self._pipeline = verifier_pipeline
        self.threshold = threshold
        self._load_lock = Lock()

    def _get_pipeline(self):
        if self._pipeline is None:
            with self._load_lock:
                if self._pipeline is None:
                    from transformers import pipeline

                    self._pipeline = pipeline(
                        task="zero-shot-image-classification",
                        model=self.MODEL_ID,
                        device=-1,
                    )
        return self._pipeline

    def verify(self, image: Image.Image, detection: Detection) -> tuple[str, float | None, str]:
        prompts = self.PROMPTS.get(detection.code)
        if prompts is None:
            return "uncertain", None, "No verification prompts are configured for this category."

        crop = image
        if detection.box:
            width, height = image.size
            box = detection.box
            crop = image.crop((
                max(0, int(box["x_min"] * width)),
                max(0, int(box["y_min"] * height)),
                min(width, max(1, int(box["x_max"] * width))),
                min(height, max(1, int(box["y_max"] * height))),
            ))
        predictions = self._get_pipeline()(crop, candidate_labels=list(prompts))
        scores = {item["label"]: float(item["score"]) for item in predictions}
        positive, negative = prompts[1], prompts[0]
        score = scores.get(positive, 0.0)
        if score >= self.threshold:
            return "supported", score, "The crop visually matches the hazard description more strongly."
        if score <= 1.0 - self.threshold:
            return "not_supported", score, "The crop matches the safer comparison description more strongly."
        return "uncertain", score, "The visual comparison is inconclusive; human review is required."


class OwlV2Detector:
    """OWLv2 candidate detector followed by a CLIP visual-consistency check; CPU inference."""

    def __init__(
        self,
        model_id: str = MODEL_ID,
        threshold: float = 0.15,
        detector_pipeline: Any | None = None,
        verifier: Any | None = None,
    ):
        if not 0 < threshold < 1:
            raise ValueError("DETECTOR_THRESHOLD must be between 0 and 1")
        self.model_id = model_id
        self.threshold = threshold
        self._pipeline = detector_pipeline
        self._load_lock = Lock()
        self.verifier = verifier if verifier is not None else ClipHazardVerifier()

    def _get_pipeline(self):
        if self._pipeline is None:
            with self._load_lock:
                if self._pipeline is None:
                    # Import lazily so the lightweight stub and unit tests do not need PyTorch.
                    from transformers import pipeline

                    self._pipeline = pipeline(
                        task="zero-shot-object-detection",
                        model=self.model_id,
                        device=-1,
                    )
        return self._pipeline

    def detect(self, image_bytes: bytes, filename: str) -> list[Detection]:
        del filename  # Real inference deliberately does not inspect the upload name.
        with Image.open(io.BytesIO(image_bytes)) as source:
            image = source.convert("RGB")
        width, height = image.size
        predictions = self._get_pipeline()(
            image,
            candidate_labels=[item.prompt for item in HAZARD_PROMPTS],
            threshold=self.threshold,
        )

        prompt_map = {item.prompt: item for item in HAZARD_PROMPTS}
        # Keep the strongest region for each hazard category to avoid duplicate alerts.
        best: dict[str, Detection] = {}
        for prediction in predictions:
            item = prompt_map.get(prediction.get("label"))
            if item is None:
                continue
            score = float(prediction.get("score", 0.0))
            if score < self.threshold:
                continue
            raw_box = prediction.get("box") or {}
            box = None
            if width > 0 and height > 0 and raw_box:
                box = {
                    "x_min": round(float(raw_box.get("xmin", 0)) / width, 4),
                    "y_min": round(float(raw_box.get("ymin", 0)) / height, 4),
                    "x_max": round(float(raw_box.get("xmax", 0)) / width, 4),
                    "y_max": round(float(raw_box.get("ymax", 0)) / height, 4),
                }
            detection = Detection(
                item.code, item.severity, item.label_en, item.label_ja, score, box
            )
            if item.code not in best or score > best[item.code].confidence:
                best[item.code] = detection

        verified: list[Detection] = []
        for detection in best.values():
            try:
                status, verify_score, note = self.verifier.verify(image, detection)
            except Exception:
                # A secondary model outage must not erase the primary model's candidate.
                status, verify_score, note = (
                    "uncertain",
                    None,
                    "Secondary visual verification was unavailable; human review is required.",
                )
            verified.append(
                Detection(
                    code=detection.code,
                    severity=detection.severity,
                    label_en=detection.label_en,
                    label_ja=detection.label_ja,
                    confidence=detection.confidence,
                    box=detection.box,
                    verification_status=status,
                    verification_score=verify_score,
                    verification_note=note,
                )
            )
        return verified


def get_detector(name: str = "stub", threshold: float = 0.15) -> Detector:
    if name == "stub":
        return KeywordStubDetector()
    if name == "owlv2":
        return OwlV2Detector(threshold=threshold)
    raise ValueError(f"Unknown detector: {name!r}")
