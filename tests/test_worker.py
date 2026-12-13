from app.models import Alert
from app.worker import process_one
from tests.conftest import upload


def test_worker_delivers_alert_and_marks_it_delivered(client, queue, session_factory, png_bytes):
    alert_id = upload(client, "no-helmet.png", png_bytes).json()["alerts"][0]["id"]
    sent = []

    assert process_one(queue, session_factory, sent.append, timeout=1) is True

    assert [a.id for a in sent] == [alert_id]
    alert = client.get("/api/alerts").json()[0]
    assert alert["status"] == "delivered" and alert["delivered_at"] is not None


def test_worker_returns_false_when_queue_is_empty(queue, session_factory):
    assert process_one(queue, session_factory, lambda a: None, timeout=1) is False


def test_duplicate_message_does_not_notify_twice(client, queue, session_factory, png_bytes):
    alert_id = upload(client, "no-helmet.png", png_bytes).json()["alerts"][0]["id"]
    queue.push({"alert_id": alert_id})  # simulate a duplicate delivery
    sent = []

    process_one(queue, session_factory, sent.append, timeout=1)
    process_one(queue, session_factory, sent.append, timeout=1)

    assert len(sent) == 1


def test_unknown_alert_id_is_dropped_without_crashing(queue, session_factory):
    queue.push({"alert_id": 424242})
    assert process_one(queue, session_factory, lambda a: None, timeout=1) is True


def test_failed_delivery_keeps_alert_queued(client, queue, session_factory, png_bytes):
    upload(client, "no-helmet.png", png_bytes)

    def broken(alert: Alert) -> None:
        raise RuntimeError("chat service down")

    assert process_one(queue, session_factory, broken, timeout=1) is True
    assert client.get("/api/alerts").json()[0]["status"] == "queued"
