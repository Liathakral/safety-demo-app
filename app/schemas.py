from datetime import datetime

from pydantic import BaseModel, ConfigDict


class FindingOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    code: str
    severity: str
    label_en: str
    label_ja: str
    confidence: float
    box: dict[str, float] | None = None
    verification_status: str = "not_run"
    verification_score: float | None = None
    verification_note: str = "No secondary verification was run."


class AlertOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    inspection_id: int
    code: str
    severity: str
    message: str
    status: str
    created_at: datetime
    delivered_at: datetime | None = None


class InspectionOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    filename: str
    created_at: datetime
    max_severity: str
    findings: list[FindingOut]
    alerts: list[AlertOut]
