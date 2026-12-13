from __future__ import annotations

from datetime import UTC, datetime

from sqlalchemy import JSON, DateTime, Float, ForeignKey, String
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column, relationship


def utcnow() -> datetime:
    return datetime.now(UTC)


class Base(DeclarativeBase):
    pass


class Inspection(Base):
    """One uploaded photo and the outcome of running the detector on it."""

    __tablename__ = "inspections"

    id: Mapped[int] = mapped_column(primary_key=True)
    filename: Mapped[str] = mapped_column(String(255))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)
    max_severity: Mapped[str] = mapped_column(String(16), default="none")

    findings: Mapped[list[Finding]] = relationship(
        back_populates="inspection", cascade="all, delete-orphan", order_by="Finding.id"
    )
    alerts: Mapped[list[Alert]] = relationship(
        back_populates="inspection", cascade="all, delete-orphan", order_by="Alert.id"
    )


class Finding(Base):
    __tablename__ = "findings"

    id: Mapped[int] = mapped_column(primary_key=True)
    inspection_id: Mapped[int] = mapped_column(ForeignKey("inspections.id"), index=True)
    code: Mapped[str] = mapped_column(String(32))
    severity: Mapped[str] = mapped_column(String(16))
    label_en: Mapped[str] = mapped_column(String(120))
    label_ja: Mapped[str] = mapped_column(String(120))
    confidence: Mapped[float] = mapped_column(Float)
    # Normalized [0, 1] image coordinates returned by object detection, if available.
    box: Mapped[dict[str, float] | None] = mapped_column(JSON, nullable=True)
    verification_status: Mapped[str] = mapped_column(String(20), default="not_run")
    verification_score: Mapped[float | None] = mapped_column(Float, nullable=True)
    verification_note: Mapped[str] = mapped_column(
        String(300), default="No secondary verification was run."
    )

    inspection: Mapped[Inspection] = relationship(back_populates="findings")


class Alert(Base):
    """A notification the worker must deliver. The database row is the source of truth;
    the Redis message only says "go look at alert N"."""

    __tablename__ = "alerts"

    id: Mapped[int] = mapped_column(primary_key=True)
    inspection_id: Mapped[int] = mapped_column(ForeignKey("inspections.id"), index=True)
    code: Mapped[str] = mapped_column(String(32))
    severity: Mapped[str] = mapped_column(String(16))
    message: Mapped[str] = mapped_column(String(400))
    status: Mapped[str] = mapped_column(String(16), default="queued", index=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)
    delivered_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)

    inspection: Mapped[Inspection] = relationship(back_populates="alerts")
