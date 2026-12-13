"""Fixtures. By default tests use SQLite and an in-memory queue, so `pytest` works anywhere.
If DATABASE_URL / REDIS_URL are set (as in CI), the same tests run against real Postgres/Redis.
"""

import io
import os
import uuid

import pytest
from fastapi.testclient import TestClient
from PIL import Image

from app.alert_queue import InMemoryAlertQueue, RedisAlertQueue
from app.config import Settings
from app.db import make_session_factory
from app.main import create_app
from app.models import Base


def make_png(size=(8, 8)) -> bytes:
    buf = io.BytesIO()
    Image.new("RGB", size, (120, 120, 120)).save(buf, "PNG")
    return buf.getvalue()


@pytest.fixture
def png_bytes() -> bytes:
    return make_png()


@pytest.fixture
def settings(tmp_path) -> Settings:
    return Settings(
        database_url=os.environ.get("DATABASE_URL", f"sqlite:///{tmp_path / 'test.db'}"),
        redis_url=os.environ.get("REDIS_URL") or None,
        queue_key=f"test:alerts:{uuid.uuid4().hex}",
        max_upload_bytes=50_000,
    )


@pytest.fixture
def queue(settings):
    if settings.redis_url:
        q = RedisAlertQueue(settings.redis_url, settings.queue_key)
        yield q
        q._client.delete(settings.queue_key)
    else:
        yield InMemoryAlertQueue()


@pytest.fixture
def app(settings, queue):
    app = create_app(settings=settings, queue=queue)
    # Start every test from empty tables (matters when DATABASE_URL points at a shared Postgres).
    Base.metadata.drop_all(app.state.engine)
    Base.metadata.create_all(app.state.engine)
    yield app
    app.state.engine.dispose()


@pytest.fixture
def client(app):
    with TestClient(app) as c:
        yield c


@pytest.fixture
def session_factory(app):
    return make_session_factory(app.state.engine)


def upload(client, name: str, data: bytes, content_type: str = "image/png"):
    return client.post("/api/inspections", files={"file": (name, data, content_type)})
