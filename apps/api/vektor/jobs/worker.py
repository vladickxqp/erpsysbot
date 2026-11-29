"""Worker process: `python -m vektor.jobs.worker`. One job at a time to keep memory low."""

import logging
import signal
import time

from vektor.core import ratelimit
from vektor.core.db import new_session
from vektor.jobs import queue
from vektor.registry import load_modules

log = logging.getLogger("vektor.worker")
_stop = False


def _handle_stop(*_):
    global _stop
    _stop = True


def main() -> None:
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s %(message)s")
    load_modules()
    signal.signal(signal.SIGTERM, _handle_stop)
    signal.signal(signal.SIGINT, _handle_stop)
    log.info("worker started, job kinds: %s", sorted(queue.HANDLERS) or "none")
    last_housekeeping = 0.0
    while not _stop:
        if time.monotonic() - last_housekeeping > 600:
            with new_session() as db:
                queue.recover_stale(db)
                ratelimit.prune(db)
                db.commit()
            last_housekeeping = time.monotonic()
        try:
            busy = queue.run_one()
        except Exception:  # noqa: BLE001 - the database may be restarting; keep the worker alive
            log.exception("worker loop error")
            busy = False
        if not busy:
            time.sleep(2)
    log.info("worker stopped")


if __name__ == "__main__":
    main()
