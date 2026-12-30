import argparse
from contextlib import contextmanager
import logging
import os
import signal
import threading

from sqlalchemy import text

from app.extensions import db
from app.utils.cancellations import expire_stale_manual_orders

DEFAULT_INTERVAL_SECONDS = 900  # 15 menit
DEFAULT_BATCH_SIZE = 50
MIN_INTERVAL_SECONDS = 60
MAX_BATCH_SIZE = 500
SCHEDULER_ENABLED_ENV = "MANUAL_EXPIRY_SCHEDULER_ENABLED"
_TRUTHY_VALUES = ("1", "true", "yes", "on")

# ID unik 64-bit untuk PostgreSQL advisory lock scheduler expiry NV-02.
NV02_ADVISORY_LOCK_ID = 730102024

_PROCESS_LOCK = threading.Lock()


def is_scheduler_enabled(env_name=SCHEDULER_ENABLED_ENV):
    """Periksa mekanisme opt-in eksplisit; default selalu NONAKTIF."""
    raw = os.getenv(env_name)
    if raw is None:
        return False
    return str(raw).strip().lower() in _TRUTHY_VALUES


def _parse_int_env(name, default, minimum=1, maximum=None):
    raw = os.getenv(name)
    if raw is None or not str(raw).strip():
        return default
    try:
        value = int(str(raw).strip())
    except ValueError:
        logging.warning(
            "MANUAL PAYMENT EXPIRY SCHEDULER INVALID ENV %s; using default=%d",
            name,
            default,
        )
        return default
    if value < minimum:
        return minimum
    if maximum is not None and value > maximum:
        return maximum
    return value


@contextmanager
def _acquire_scheduler_lock(target_app, process_lock=None):
    """Cegah eksekusi scheduler bertumpuk (process lock + PG advisory lock)."""
    local_lock = process_lock if process_lock is not None else _PROCESS_LOCK
    if not local_lock.acquire(blocking=False):
        yield False
        return

    pg_conn = None
    pg_locked = False
    try:
        dialect_name = db.engine.dialect.name
        if dialect_name == "postgresql":
            pg_conn = db.engine.connect()
            pg_locked = bool(
                pg_conn.execute(
                    text("SELECT pg_try_advisory_lock(:lock_id)"),
                    {"lock_id": NV02_ADVISORY_LOCK_ID},
                ).scalar()
            )
            # Pastikan transaksi implicit pada koneksi lock ditutup agar tidak idle in transaction.
            pg_conn.commit()
            if not pg_locked:
                yield False
                return
        yield True
    finally:
        try:
            if pg_locked and pg_conn is not None:
                try:
                    pg_conn.execute(
                        text("SELECT pg_advisory_unlock(:lock_id)"),
                        {"lock_id": NV02_ADVISORY_LOCK_ID},
                    )
                    pg_conn.commit()
                except Exception:
                    logging.warning(
                        "MANUAL PAYMENT EXPIRY SCHEDULER ADVISORY UNLOCK FAILED"
                    )
        finally:
            if pg_conn is not None:
                pg_conn.close()
            local_lock.release()


def run_expiry_cycle(target_app, batch_size=DEFAULT_BATCH_SIZE, now=None, process_lock=None):
    """Jalankan satu siklus expiry secara aman dan tahan kegagalan."""
    bounded_batch = max(1, min(MAX_BATCH_SIZE, int(batch_size or DEFAULT_BATCH_SIZE)))
    with target_app.app_context():
        try:
            with _acquire_scheduler_lock(target_app, process_lock=process_lock) as acquired:
                if not acquired:
                    logging.info(
                        "MANUAL PAYMENT EXPIRY SCHEDULER SKIPPED: lock_held=true"
                    )
                    return {
                        "status": "skipped_locked",
                        "checked": 0,
                        "expired": 0,
                        "skipped": 0,
                        "failed": 0,
                    }

                summary = expire_stale_manual_orders(batch_size=bounded_batch, now=now)
                logging.info(
                    "MANUAL PAYMENT EXPIRY SCHEDULER CYCLE OK: checked=%d, expired=%d, skipped=%d, failed=%d",
                    summary["checked"],
                    summary["expired"],
                    summary["skipped"],
                    summary["failed"],
                )
                return {"status": "ok", **summary}
        except Exception as exc:
            try:
                db.session.rollback()
            except Exception:
                pass
            logging.error(
                "MANUAL PAYMENT EXPIRY SCHEDULER CYCLE FAILED: error_type=%s",
                type(exc).__name__,
            )
            return {
                "status": "failed",
                "checked": 0,
                "expired": 0,
                "skipped": 0,
                "failed": 1,
            }


def run_scheduler_loop(
    target_app,
    interval_seconds=DEFAULT_INTERVAL_SECONDS,
    batch_size=DEFAULT_BATCH_SIZE,
    max_cycles=None,
    stop_event=None,
    run_on_startup=True,
    process_lock=None,
):
    """Loop scheduler periodik setiap ``interval_seconds`` detik (default 15 menit)."""
    interval = max(1, int(interval_seconds))
    stopper = stop_event if stop_event is not None else threading.Event()
    cycles = 0
    results = []

    logging.info(
        "MANUAL PAYMENT EXPIRY SCHEDULER STARTED: interval_seconds=%d, batch_size=%d",
        interval,
        batch_size,
    )

    if not run_on_startup:
        if stopper.wait(interval):
            logging.info("MANUAL PAYMENT EXPIRY SCHEDULER STOPPED")
            return results

    while not stopper.is_set():
        result = run_expiry_cycle(
            target_app,
            batch_size=batch_size,
            process_lock=process_lock,
        )
        results.append(result)
        cycles += 1

        if max_cycles is not None and cycles >= max_cycles:
            break

        if stopper.wait(interval):
            break

    logging.info("MANUAL PAYMENT EXPIRY SCHEDULER STOPPED: cycles=%d", cycles)
    return results


def _build_parser():
    parser = argparse.ArgumentParser(
        description="Scheduler otomatis pembatalan pesanan transfer manual > 24 jam (NV-02)."
    )
    parser.add_argument(
        "--once",
        action="store_true",
        help="Jalankan satu siklus lalu keluar.",
    )
    parser.add_argument(
        "--interval-seconds",
        type=int,
        default=None,
        help=f"Interval antar siklus dalam detik (default: env atau {DEFAULT_INTERVAL_SECONDS}).",
    )
    parser.add_argument(
        "--batch-size",
        type=int,
        default=None,
        help=f"Ukuran batch per query (default: env atau {DEFAULT_BATCH_SIZE}).",
    )
    return parser


def main(argv=None):
    logging.basicConfig(
        level=logging.INFO,
        format="%(asctime)s [%(levelname)s] %(message)s",
        datefmt="%Y-%m-%d %H:%M:%S",
    )
    args = _build_parser().parse_args(argv)

    interval_seconds = (
        args.interval_seconds
        if args.interval_seconds is not None
        else _parse_int_env(
            "MANUAL_EXPIRY_INTERVAL_SECONDS",
            DEFAULT_INTERVAL_SECONDS,
            minimum=MIN_INTERVAL_SECONDS,
        )
    )
    batch_size = (
        args.batch_size
        if args.batch_size is not None
        else _parse_int_env(
            "MANUAL_EXPIRY_BATCH_SIZE",
            DEFAULT_BATCH_SIZE,
            minimum=1,
            maximum=MAX_BATCH_SIZE,
        )
    )

    if not is_scheduler_enabled():
        logging.info(
            "MANUAL PAYMENT EXPIRY SCHEDULER DISABLED: set %s=true to enable explicitly",
            SCHEDULER_ENABLED_ENV,
        )
        return 0

    from app.app import app

    stop_event = threading.Event()

    def _handle_signal(signum, _frame):
        logging.info("MANUAL PAYMENT EXPIRY SCHEDULER SIGNAL RECEIVED: signum=%s", signum)
        stop_event.set()

    signal.signal(signal.SIGTERM, _handle_signal)
    signal.signal(signal.SIGINT, _handle_signal)

    if args.once:
        res = run_expiry_cycle(app, batch_size=batch_size)
        return 0 if res["status"] in ("ok", "skipped_locked") else 1

    run_scheduler_loop(
        app,
        interval_seconds=max(MIN_INTERVAL_SECONDS, interval_seconds),
        batch_size=batch_size,
        stop_event=stop_event,
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
