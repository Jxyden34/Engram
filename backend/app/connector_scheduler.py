import logging
import time

from app.config import settings
from app.media import expire_originals
from app.notifications import refresh_all
from app.connectors import queue_due_connectors
from app.memory_agent import queue_due_scans
from app.dream_lab import queue_due_dreams
from app.licensing import require_commercial_license


def main():
    interval = max(settings().connector_scheduler_interval_seconds, 30)
    while True:
        for task in (queue_due_connectors, queue_due_scans, queue_due_dreams, refresh_all, expire_originals):
            try:
                require_commercial_license()
                task()
            except Exception:
                logging.error("Scheduler task %s failed", task.__name__)
        time.sleep(interval)


if __name__ == "__main__":
    main()
