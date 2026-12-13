from app.config import Settings


def test_defaults(monkeypatch):
    for name in (
        "DATABASE_URL",
        "REDIS_URL",
        "QUEUE_KEY",
        "MAX_UPLOAD_BYTES",
        "ALERT_MIN_SEVERITY",
    ):
        monkeypatch.delenv(name, raising=False)
    s = Settings.from_env()
    assert s.database_url.startswith("sqlite")
    assert s.redis_url is None
    assert s.alert_min_severity == "high"


def test_values_come_from_the_environment(monkeypatch):
    monkeypatch.setenv("DATABASE_URL", "postgresql+psycopg://u:p@db/x")
    monkeypatch.setenv("REDIS_URL", "redis://cache:6379/1")
    monkeypatch.setenv("MAX_UPLOAD_BYTES", "1234")
    monkeypatch.setenv("ALERT_MIN_SEVERITY", "critical")
    s = Settings.from_env()
    assert s.database_url == "postgresql+psycopg://u:p@db/x"
    assert s.redis_url == "redis://cache:6379/1"
    assert s.max_upload_bytes == 1234
    assert s.alert_min_severity == "critical"


def test_empty_redis_url_means_no_redis(monkeypatch):
    monkeypatch.setenv("REDIS_URL", "")
    assert Settings.from_env().redis_url is None
