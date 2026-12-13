import os
from dataclasses import dataclass


@dataclass(frozen=True)
class Settings:
    database_url: str = "sqlite:///./demo.db"
    redis_url: str | None = None
    queue_key: str = "safety:alerts"
    max_upload_bytes: int = 5 * 1024 * 1024
    # Findings at or above this severity create an alert for the worker to deliver.
    alert_min_severity: str = "high"

    @classmethod
    def from_env(cls) -> "Settings":
        defaults = cls()
        return cls(
            database_url=os.environ.get("DATABASE_URL", defaults.database_url),
            redis_url=os.environ.get("REDIS_URL") or None,
            queue_key=os.environ.get("QUEUE_KEY", defaults.queue_key),
            max_upload_bytes=int(os.environ.get("MAX_UPLOAD_BYTES", defaults.max_upload_bytes)),
            alert_min_severity=os.environ.get("ALERT_MIN_SEVERITY", defaults.alert_min_severity),
        )
