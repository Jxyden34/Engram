import logging
import time

from app.config import settings
from app.notifications import refresh_all
from app.connectors import queue_due_connectors
from app.memory_agent import queue_due_scans


def main():
    interval = max(settings().connector_scheduler_interval_seconds, 30)
    while True:
        for task in (queue_due_connectors, queue_due_scans, refresh_all):
            try:
                task()
            except Exception:
                logging.error("Scheduler task %s failed", task.__name__)
        time.sleep(interval)


if __name__ == "__main__":
    main()
