import io
import logging
import os
from pathlib import Path
from typing import Annotated

from fastapi import FastAPI, File, HTTPException, Query, UploadFile
from fastapi.responses import FileResponse, JSONResponse
from PIL import Image, UnidentifiedImageError
from sqlalchemy import inspect, select, text
from sqlalchemy.orm import selectinload

from app.alert_queue import AlertQueue, build_queue
from app.config import Settings
from app.db import make_engine, make_session_factory
from app.detector import Detector, get_detector, severity_rank
from app.models import Alert, Base, Finding, Inspection
from app.schemas import AlertOut, InspectionOut

logger = logging.getLogger("safety.api")
STATIC_DIR = Path(__file__).parent / "static"


def create_app(
    settings: Settings | None = None,
    queue: AlertQueue | None = None,
    detector: Detector | None = None,
) -> FastAPI:
    settings = settings or Settings.from_env()
    queue = queue or build_queue(settings)
    detector = detector or get_detector(
        os.environ.get("DETECTOR", "stub"),
        threshold=float(os.environ.get("DETECTOR_THRESHOLD", "0.15")),
    )

    engine = make_engine(settings.database_url)
    Base.metadata.create_all(engine)
    # Lightweight additive migration for databases created by the original demo.
    finding_columns = {column["name"] for column in inspect(engine).get_columns("findings")}
    with engine.begin() as connection:
        if "box" not in finding_columns:
            connection.execute(text("ALTER TABLE findings ADD COLUMN box JSON"))
        if "verification_status" not in finding_columns:
            connection.execute(
                text(
                    "ALTER TABLE findings ADD COLUMN verification_status "
                    "VARCHAR(20) NOT NULL DEFAULT 'not_run'"
                )
            )
        if "verification_score" not in finding_columns:
            connection.execute(text("ALTER TABLE findings ADD COLUMN verification_score FLOAT"))
        if "verification_note" not in finding_columns:
            connection.execute(
                text(
                    "ALTER TABLE findings ADD COLUMN verification_note "
                    "VARCHAR(300) NOT NULL DEFAULT 'No secondary verification was run.'"
                )
            )
    session_factory = make_session_factory(engine)

    app = FastAPI(title="Site safety demo", version="0.2.0")
    app.state.engine = engine
    app.state.queue = queue
    app.state.detector = detector

    @app.get("/", include_in_schema=False)
    def index() -> FileResponse:
        return FileResponse(STATIC_DIR / "index.html")

    @app.get("/health")
    def health():
        problems = []
        try:
            with engine.connect() as conn:
                conn.execute(text("SELECT 1"))
        except Exception:
            logger.exception("database health check failed")
            problems.append("database")
        try:
            queue_size = queue.size()
        except Exception:
            logger.exception("queue health check failed")
            problems.append("queue")
            queue_size = None
        if problems:
            return JSONResponse({"status": "degraded", "problems": problems}, status_code=503)
        return {"status": "ok", "queue_size": queue_size, "detector": type(detector).__name__}

    @app.post("/api/inspections", response_model=InspectionOut, status_code=201)
    def create_inspection(file: Annotated[UploadFile, File()]):
        data = file.file.read(settings.max_upload_bytes + 1)
        if len(data) > settings.max_upload_bytes:
            raise HTTPException(413, f"File is larger than {settings.max_upload_bytes} bytes")
        try:
            with Image.open(io.BytesIO(data)) as img:
                img.verify()
        except (UnidentifiedImageError, OSError, SyntaxError):
            raise HTTPException(415, "File is not a valid image") from None

        filename = os.path.basename(file.filename or "upload")[:255] or "upload"
        # The real detector receives the image bytes; the filename is metadata only.
        detections = detector.detect(data, filename)
        threshold = severity_rank(settings.alert_min_severity)

        with session_factory() as session:
            inspection = Inspection(filename=filename)
            worst = "none"
            for d in detections:
                inspection.findings.append(
                    Finding(
                        code=d.code,
                        severity=d.severity,
                        label_en=d.label_en,
                        label_ja=d.label_ja,
                        confidence=d.confidence,
                        box=d.box,
                        verification_status=d.verification_status,
                        verification_score=d.verification_score,
                        verification_note=d.verification_note,
                    )
                )
                if severity_rank(d.severity) > severity_rank(worst):
                    worst = d.severity
                # A negative second-stage check suppresses automatic alerting, but the
                # candidate remains stored for transparency and auditability.
                if (
                    severity_rank(d.severity) >= threshold
                    and d.verification_status != "not_supported"
                ):
                    inspection.alerts.append(
                        Alert(
                            code=d.code,
                            severity=d.severity,
                            message=f"[{d.severity}] {d.label_ja} / {d.label_en} ({filename})",
                        )
                    )
            inspection.max_severity = worst
            session.add(inspection)
            session.commit()
            result = InspectionOut.model_validate(inspection)
            alert_ids = [a.id for a in inspection.alerts]

        # Enqueue only after the commit, so the worker can always find the row it is told about.
        # If Redis is down the alert stays "queued" in the database.
        for alert_id in alert_ids:
            try:
                queue.push({"alert_id": alert_id})
            except Exception:
                logger.exception("could not enqueue alert %s; left as 'queued'", alert_id)
        return result

    @app.get("/api/inspections", response_model=list[InspectionOut])
    def list_inspections(limit: int = Query(20, ge=1, le=100)):
        with session_factory() as session:
            rows = session.scalars(
                select(Inspection)
                .options(selectinload(Inspection.findings), selectinload(Inspection.alerts))
                .order_by(Inspection.id.desc())
                .limit(limit)
            ).all()
            return [InspectionOut.model_validate(r) for r in rows]

    @app.get("/api/inspections/{inspection_id}", response_model=InspectionOut)
    def get_inspection(inspection_id: int):
        with session_factory() as session:
            row = session.get(Inspection, inspection_id)
            if row is None:
                raise HTTPException(404, "Inspection not found")
            return InspectionOut.model_validate(row)

    @app.get("/api/alerts", response_model=list[AlertOut])
    def list_alerts(
        status: str | None = Query(None, pattern="^(queued|delivered)$"),
        limit: int = Query(20, ge=1, le=100),
    ):
        with session_factory() as session:
            stmt = select(Alert).order_by(Alert.id.desc()).limit(limit)
            if status:
                stmt = stmt.where(Alert.status == status)
            return [AlertOut.model_validate(a) for a in session.scalars(stmt).all()]

    return app
