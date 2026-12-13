"""Background worker: takes alert ids off the queue and "delivers" them.

Delivery here is a log line. Swap `log_notifier` for LINE WORKS, Slack, email or SMS.
"""

import logging
import signal
import sys
import threading
from collections.abc import Callable

from sqlalchemy.orm import sessionmaker

from app.alert_queue import AlertQueue, build_queue
from app.config import Settings
from app.db import make_engine, make_session_factory
from app.models import Alert, utcnow

logger = logging.getLogger("safety.worker")

Notifier = Callable[[Alert], None]


def log_notifier(alert: Alert) -> None:
    logger.warning("ALERT %s: %s", alert.id, alert.message)


def process_one(
    queue: AlertQueue, session_factory: sessionmaker, notifier: Notifier, timeout: int = 1
) -> bool:
    """Handle at most one message. Returns False if the queue was empty.

    Safe to run twice for the same alert: an already delivered alert is skipped, so a
    duplicate message cannot notify anyone twice.
    """
    payload = queue.pop(timeout=timeout)
    if payload is None:
        return False
    with session_factory() as session:
        alert = session.get(Alert, payload["alert_id"])
        if alert is None:
            logger.warning("alert %s not found; dropping message", payload["alert_id"])
            return True
        if alert.status == "delivered":
            return True
        try:
            notifier(alert)
        except Exception:
            # Leave the alert "queued" in the database so it can be retried or inspected.
            logger.exception("delivery failed for alert %s", alert.id)
            return True
        alert.status = "delivered"
        alert.delivered_at = utcnow()
        session.commit()
    return True


def main() -> None:
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s %(message)s")
    settings = Settings.from_env()
    if not settings.redis_url:
        sys.exit("REDIS_URL is required: the worker and the API must share a real queue.")
    queue = build_queue(settings)
    session_factory = make_session_factory(make_engine(settings.database_url))

    stop = threading.Event()
    signal.signal(signal.SIGTERM, lambda *_: stop.set())
    signal.signal(signal.SIGINT, lambda *_: stop.set())

    logger.info("worker started")
    while not stop.is_set():
        process_one(queue, session_factory, log_notifier, timeout=2)
    logger.info("worker stopped")


if __name__ == "__main__":
    main()
