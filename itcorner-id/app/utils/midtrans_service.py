import hashlib
import hmac
import logging
import secrets
import threading
import time
from datetime import datetime, timezone
from decimal import Decimal, InvalidOperation
from urllib.parse import quote

import redis
import requests
from flask import current_app
from redis.exceptions import RedisError

from app.extensions import db
from app.models import (
    Order,
    OrderCancellationRequest,
    Payment,
    Product,
    User,
)

MIDTRANS_PAYMENT_METHOD = "Midtrans Snap"

SANDBOX_SNAP_API_URL = "https://app.sandbox.midtrans.com/snap/v1/transactions"
PRODUCTION_SNAP_API_URL = "https://app.midtrans.com/snap/v1/transactions"

SANDBOX_SNAP_JS_URL = "https://app.sandbox.midtrans.com/snap/snap.js"
PRODUCTION_SNAP_JS_URL = "https://app.midtrans.com/snap/snap.js"

SANDBOX_STATUS_API_URL_TEMPLATE = "https://api.sandbox.midtrans.com/v2/{order_id}/status"
PRODUCTION_STATUS_API_URL_TEMPLATE = "https://api.midtrans.com/v2/{order_id}/status"

SNAP_INFLIGHT_LOCK_PREFIX = "itcorner:snap_inflight:"
SNAP_INFLIGHT_TTL_SECONDS = 25
SNAP_INFLIGHT_WAIT_SECONDS = 7.0
SNAP_INFLIGHT_POLL_INTERVAL = 0.2

STATUS_POLL_COOLDOWN_PREFIX = "itcorner:midtrans_status_cooldown:"
STATUS_POLL_COOLDOWN_SECONDS = 5

_LUA_RELEASE_LOCK = """
if redis.call("get", KEYS[1]) == ARGV[1] then
    return redis.call("del", KEYS[1])
else
    return 0
end
"""

_LUA_RENEW_LOCK = """
if redis.call("get", KEYS[1]) == ARGV[1] then
    return redis.call("expire", KEYS[1], tonumber(ARGV[2]))
else
    return 0
end
"""


class MidtransServiceError(Exception):
    """Error aman ketika komunikasi ke Midtrans Snap API gagal."""


class MidtransStatusTimeoutError(MidtransServiceError):
    """Error khusus ketika panggilan status ke Midtrans API mengalami timeout."""


class SnapLockUnavailableError(Exception):
    """Error saat koordinasi Redis single-flight lock tidak tersedia (fail closed)."""


class ThreadSafeFakeRedis:
    """Fake Redis thread-safe untuk unit test terisolasi (mendukung SET NX EX dan Lua owner check)."""

    def __init__(self):
        self._lock = threading.RLock()
        self._store = {}

    def _purge_if_expired(self, key):
        entry = self._store.get(key)
        if entry is None:
            return None
        val, expires_at = entry
        if expires_at is not None and time.monotonic() >= expires_at:
            self._store.pop(key, None)
            return None
        return val

    def get(self, key):
        with self._lock:
            return self._purge_if_expired(key)

    def ttl(self, key):
        with self._lock:
            entry = self._store.get(key)
            if entry is None:
                return -2
            _, expires_at = entry
            if expires_at is None:
                return -1
            rem = expires_at - time.monotonic()
            if rem <= 0:
                self._store.pop(key, None)
                return -2
            return max(1, int(rem))

    def set(self, key, value, nx=False, ex=None):
        with self._lock:
            existing = self._purge_if_expired(key)
            if nx and existing is not None:
                return False
            expires_at = (time.monotonic() + float(ex)) if ex is not None else None
            self._store[key] = (value, expires_at)
            return True

    def eval(self, script, numkeys, *keys_and_args):
        if int(numkeys) != 1 or len(keys_and_args) < 2:
            raise ValueError("Unsupported Lua invocation")
        key = keys_and_args[0]
        owner_token = keys_and_args[1]
        with self._lock:
            current = self._purge_if_expired(key)
            if current != owner_token:
                return 0
            if "del" in script:
                self._store.pop(key, None)
                return 1
            if "expire" in script:
                ttl_val = float(keys_and_args[2])
                self._store[key] = (current, time.monotonic() + ttl_val)
                return 1
            raise ValueError("Unsupported Lua script")


def is_midtrans_available(config=None):
    """Pastikan Midtrans diaktifkan dan credential Sandbox/Prod tersedia."""
    cfg = config if config is not None else current_app.config
    enabled = bool(cfg.get("MIDTRANS_ENABLED"))
    server_key = (cfg.get("MIDTRANS_SERVER_KEY") or "").strip()
    client_key = (cfg.get("MIDTRANS_CLIENT_KEY") or "").strip()
    return enabled and bool(server_key) and bool(client_key)


def get_midtrans_signature_key(config=None):
    """Ambil key validasi signature webhook Midtrans dengan fallback ke Server Key."""
    cfg = config if config is not None else current_app.config
    signature_key = (cfg.get("MIDTRANS_SIGNATURE_KEY") or "").strip()
    if signature_key:
        return signature_key
    return (cfg.get("MIDTRANS_SERVER_KEY") or "").strip()


def get_midtrans_snap_api_url(is_production=False):
    return PRODUCTION_SNAP_API_URL if is_production else SANDBOX_SNAP_API_URL


def get_midtrans_snap_js_url(is_production=False):
    return PRODUCTION_SNAP_JS_URL if is_production else SANDBOX_SNAP_JS_URL


def get_midtrans_status_api_url(order_id, is_production=False):
    """Bangun URL Core API Status Midtrans berdasarkan mode dan order_id aman."""
    encoded_order_id = quote(str(order_id or "").strip(), safe="")
    template = (
        PRODUCTION_STATUS_API_URL_TEMPLATE
        if is_production
        else SANDBOX_STATUS_API_URL_TEMPLATE
    )
    return template.format(order_id=encoded_order_id)


def fetch_midtrans_transaction_status(
    order_id,
    server_key,
    is_production=False,
    timeout=10,
):
    """Ambil status transaksi langsung dari Midtrans Core Status API melalui Basic Auth."""
    clean_order_id = str(order_id or "").strip()
    if not clean_order_id:
        raise MidtransServiceError("Nomor pesanan tidak valid.")

    if not server_key:
        raise MidtransServiceError("Konfigurasi Server Key Midtrans belum tersedia.")

    api_url = get_midtrans_status_api_url(clean_order_id, is_production=is_production)

    try:
        response = requests.get(
            api_url,
            auth=(server_key, ""),
            headers={"Accept": "application/json"},
            timeout=timeout,
        )
    except requests.Timeout as exc:
        logging.warning("MIDTRANS STATUS TIMEOUT: order_id=%s", clean_order_id)
        raise MidtransStatusTimeoutError("Koneksi ke Midtrans timeout.") from exc
    except requests.RequestException as exc:
        logging.warning(
            "MIDTRANS STATUS REQUEST ERROR: order_id=%s (%s)",
            clean_order_id,
            type(exc).__name__,
        )
        raise MidtransServiceError("Gagal menghubungi layanan Midtrans.") from exc

    if response.status_code == 404:
        logging.info("MIDTRANS STATUS NOT FOUND (404): order_id=%s", clean_order_id)
        return {"_not_found": True, "status_code": "404"}

    if response.status_code < 200 or response.status_code >= 300:
        logging.warning(
            "MIDTRANS STATUS HTTP ERROR: order_id=%s, status_code=%s",
            clean_order_id,
            response.status_code,
        )
        raise MidtransServiceError(
            "Midtrans menolak atau gagal memproses permintaan status transaksi."
        )

    try:
        data = response.json()
    except ValueError as exc:
        logging.warning("MIDTRANS STATUS INVALID JSON: order_id=%s", clean_order_id)
        raise MidtransServiceError("Respons status Midtrans tidak valid.") from exc

    if not isinstance(data, dict):
        logging.warning("MIDTRANS STATUS NON-DICT JSON: order_id=%s", clean_order_id)
        raise MidtransServiceError("Respons status Midtrans tidak valid.")

    # Core API kadang mengembalikan HTTP 200 dengan status_code JSON "404" ketika transaksi belum terbentuk.
    if (
        str(data.get("status_code") or "").strip() == "404"
        and not str(data.get("transaction_status") or "").strip()
    ):
        logging.info("MIDTRANS STATUS JSON 404: order_id=%s", clean_order_id)
        return {"_not_found": True, "status_code": "404"}

    return data


def build_snap_payload(order, user, finish_url=None):
    """Susun payload Midtrans Snap dari data aktual Order di database."""
    total_dec = Decimal(order.total_amount)
    gross_amount = int(total_dec)
    if total_dec <= 0 or Decimal(gross_amount) != total_dec:
        raise MidtransServiceError("Nominal transaksi tidak valid untuk Midtrans Snap.")

    item_details = []
    computed_total = 0

    for item in order.items:
        unit_price = int(Decimal(item.price_at_purchase or 0))
        quantity = int(item.quantity or 0)
        product_name = (
            item.product.name if item.product else f"Produk #{item.product_id}"
        )
        computed_total += unit_price * quantity
        item_details.append({
            "id": str(item.product_id),
            "price": unit_price,
            "quantity": quantity,
            "name": product_name[:50],
        })

    shipping_fee = int(Decimal(order.shipping_fee or 0))
    if shipping_fee > 0:
        computed_total += shipping_fee
        item_details.append({
            "id": "SHIPPING",
            "price": shipping_fee,
            "quantity": 1,
            "name": "Ongkos Kirim ITCorner.id",
        })

    if computed_total != gross_amount:
        raise MidtransServiceError("Total rincian pesanan tidak cocok dengan invoice.")

    phone = (user.phone or order.recipient_phone or "").strip()
    payload = {
        "transaction_details": {
            "order_id": order.id,
            "gross_amount": gross_amount,
        },
        "item_details": item_details,
        "customer_details": {
            "first_name": (user.name or order.recipient_name or "Pelanggan")[:50],
            "email": user.email,
            "phone": phone[:20],
            "shipping_address": {
                "first_name": (order.recipient_name or "Pelanggan")[:50],
                "phone": (order.recipient_phone or "")[:20],
                "address": (order.shipping_address or "")[:200],
                "city": (order.city or "")[:50],
                "postal_code": (order.postal_code or "")[:10],
                "country_code": "IDN",
            },
        },
    }
    if finish_url:
        payload["callbacks"] = {"finish": finish_url}

    return payload


def create_snap_transaction(
    order,
    user,
    server_key,
    is_production=False,
    finish_url=None,
    timeout=15,
    payload=None,
):
    """Minta Snap Token ke Midtrans API melalui backend tanpa membocorkan key."""
    if not server_key:
        raise MidtransServiceError("Konfigurasi Server Key Midtrans belum tersedia.")

    api_url = get_midtrans_snap_api_url(is_production=is_production)
    if payload is None:
        payload = build_snap_payload(order, user, finish_url=finish_url)
    tx_order_id = (
        (payload.get("transaction_details") or {}).get("order_id")
        or getattr(order, "id", "-")
    )

    try:
        response = requests.post(
            api_url,
            json=payload,
            auth=(server_key, ""),
            headers={
                "Accept": "application/json",
                "Content-Type": "application/json",
            },
            timeout=timeout,
        )
    except requests.Timeout as exc:
        logging.warning("MIDTRANS SNAP TIMEOUT: order_id=%s", tx_order_id)
        raise MidtransServiceError("Koneksi ke Midtrans timeout.") from exc
    except requests.RequestException as exc:
        logging.warning(
            "MIDTRANS SNAP REQUEST ERROR: order_id=%s (%s)",
            tx_order_id,
            type(exc).__name__,
        )
        raise MidtransServiceError("Gagal menghubungi layanan Midtrans.") from exc

    if response.status_code < 200 or response.status_code >= 300:
        logging.warning(
            "MIDTRANS SNAP HTTP ERROR: order_id=%s, status_code=%s",
            tx_order_id,
            response.status_code,
        )
        raise MidtransServiceError("Midtrans menolak pembuatan transaksi Snap.")

    try:
        data = response.json()
    except ValueError as exc:
        logging.warning("MIDTRANS SNAP INVALID JSON: order_id=%s", tx_order_id)
        raise MidtransServiceError("Respons Midtrans tidak valid.") from exc

    token = (data.get("token") or "").strip()
    redirect_url = (data.get("redirect_url") or "").strip() or None
    if not token:
        logging.warning("MIDTRANS SNAP MISSING TOKEN: order_id=%s", tx_order_id)
        raise MidtransServiceError("Snap Token tidak diterima dari Midtrans.")

    return {
        "token": token,
        "redirect_url": redirect_url,
    }


def get_snap_inflight_lock_key(order_id):
    return f"{SNAP_INFLIGHT_LOCK_PREFIX}{order_id}"


def get_snap_redis_client(app=None):
    """Ambil klien Redis untuk koordinasi single-flight Midtrans Snap (fail-closed di produksi)."""
    target_app = app if app is not None else current_app
    cfg = target_app.config

    if "MIDTRANS_SNAP_REDIS_CLIENT" in cfg and cfg["MIDTRANS_SNAP_REDIS_CLIENT"] is not None:
        return cfg["MIDTRANS_SNAP_REDIS_CLIENT"]

    storage_uri = (cfg.get("RATELIMIT_STORAGE_URI") or "").strip()
    if storage_uri.startswith(("redis://", "rediss://", "unix://")):
        client = target_app.extensions.get("midtrans_snap_redis_client")
        if client is None:
            client = redis.Redis.from_url(
                storage_uri,
                decode_responses=True,
                socket_connect_timeout=2,
                socket_timeout=2,
            )
            target_app.extensions["midtrans_snap_redis_client"] = client
        return client

    # Hanya diizinkan memakai fake Redis terisolasi saat unit test TESTING dengan URI memory://.
    if cfg.get("TESTING") and storage_uri == "memory://":
        fake = target_app.extensions.get("midtrans_snap_test_redis")
        if fake is None:
            fake = ThreadSafeFakeRedis()
            target_app.extensions["midtrans_snap_test_redis"] = fake
        return fake

    raise SnapLockUnavailableError("Konfigurasi Redis untuk Snap single-flight tidak tersedia.")


def _acquire_snap_inflight_lock(redis_client, lock_key, owner_token, ttl_seconds):
    try:
        return bool(redis_client.set(lock_key, owner_token, nx=True, ex=ttl_seconds))
    except RedisError as exc:
        raise SnapLockUnavailableError("Koneksi Redis gagal saat mengakuisisi lock.") from exc


def _renew_snap_inflight_lock(redis_client, lock_key, owner_token, ttl_seconds):
    try:
        return int(redis_client.eval(_LUA_RENEW_LOCK, 1, lock_key, owner_token, int(ttl_seconds))) == 1
    except RedisError as exc:
        raise SnapLockUnavailableError("Koneksi Redis gagal saat memperpanjang lease lock.") from exc


def _release_snap_inflight_lock(redis_client, lock_key, owner_token):
    try:
        released = int(redis_client.eval(_LUA_RELEASE_LOCK, 1, lock_key, owner_token))
        if released == 0:
            logging.warning("MIDTRANS SNAP LOCK RELEASE SKIPPED (OWNERSHIP LOST): key=%s", lock_key)
        return released == 1
    except RedisError:
        logging.warning("MIDTRANS SNAP LOCK RELEASE FAILED: key=%s", lock_key)
        return False


def _snap_state_error_response(order, payment, pending_cancel, in_flight_conflict=False):
    if payment is None or payment.method != MIDTRANS_PAYMENT_METHOD:
        return (
            "error",
            400,
            "Pesanan ini tidak menggunakan metode Midtrans Snap.",
            None,
            None,
        )

    conflict_code = 409 if in_flight_conflict else 400
    if pending_cancel is not None:
        return (
            "conflict",
            conflict_code,
            "Pesanan memiliki permintaan pembatalan yang menunggu Admin.",
            None,
            None,
        )
    if payment.status == "Ditolak":
        return (
            "conflict",
            400,
            "Pembayaran Midtrans sebelumnya ditolak atau kedaluwarsa. Silakan buat pesanan baru.",
            None,
            None,
        )
    if order.status == "Dibatalkan" or payment.status == "Dibatalkan":
        return (
            "conflict",
            conflict_code,
            "Pesanan telah dibatalkan sehingga sesi pembayaran tidak disimpan.",
            None,
            None,
        )
    if order.status != "Menunggu Pembayaran":
        return (
            "conflict",
            conflict_code,
            "Status pesanan tidak memungkinkan pembayaran ulang.",
            None,
            None,
        )
    if payment.status != "Menunggu Pembayaran":
        return (
            "conflict",
            conflict_code,
            "Status pembayaran tidak memungkinkan pembayaran ulang.",
            None,
            None,
        )
    return None


def _inspect_snap_state_and_payload(order_id, user_id, finish_url=None, build_payload=False, in_flight_conflict=False):
    """Baca status Order/Payment saat ini dan tutup transaksi baca segera."""
    try:
        order = Order.query.filter_by(id=order_id, user_id=user_id).first()
        if order is None:
            return ("error", 404, "Pesanan tidak ditemukan.", None, None), None

        payment = Payment.query.filter_by(order_id=order.id, user_id=user_id).first()
        pending_cancel = (
            OrderCancellationRequest.query
            .filter_by(order_id=order.id, status="Menunggu Persetujuan")
            .first()
        )
        err = _snap_state_error_response(
            order, payment, pending_cancel, in_flight_conflict=in_flight_conflict
        )
        if err is not None:
            return err, None

        if payment.snap_token:
            return ("reused", 200, None, payment.snap_token, payment.snap_redirect_url), None

        if not build_payload:
            return None, None

        user = db.session.get(User, user_id)
        if user is None or user.status != "Aktif":
            return ("error", 401, "Akun tidak valid atau tidak aktif.", None, None), None

        payload = build_snap_payload(order, user, finish_url=finish_url)
        return None, payload
    finally:
        db.session.rollback()


def _create_snap_with_lease_heartbeat(
    redis_client,
    lock_key,
    owner_token,
    ttl_seconds,
    server_key,
    is_production,
    finish_url,
    payload,
):
    """Jalankan HTTP request Midtrans sambil memperpanjang lease TTL jika worker masih hidup."""
    stop_event = threading.Event()
    lease_state = {"lost": False, "redis_failed": False}
    interval = max(0.05, float(ttl_seconds) / 3.0)

    def _heartbeat():
        while not stop_event.wait(interval):
            try:
                still_owner = _renew_snap_inflight_lock(
                    redis_client, lock_key, owner_token, ttl_seconds
                )
                if not still_owner:
                    lease_state["lost"] = True
                    break
            except SnapLockUnavailableError:
                lease_state["redis_failed"] = True
                break

    hb_thread = threading.Thread(target=_heartbeat, daemon=True)
    hb_thread.start()
    try:
        snap_data = create_snap_transaction(
            order=None,
            user=None,
            server_key=server_key,
            is_production=is_production,
            finish_url=finish_url,
            payload=payload,
        )
        return snap_data, lease_state
    finally:
        stop_event.set()
        hb_thread.join(timeout=1.0)


def execute_snap_token_singleflight(
    order_id,
    user_id,
    finish_url,
    server_key,
    is_production=False,
):
    """Koordinasikan pembuatan Midtrans Snap Token memakai Redis single-flight + pengaman akhir PostgreSQL."""
    # Cek cepat sebelum menghubungi Redis bila token sudah tersimpan atau status sudah berubah.
    pre_result, _ = _inspect_snap_state_and_payload(
        order_id, user_id, finish_url=finish_url, build_payload=False, in_flight_conflict=False
    )
    if pre_result is not None:
        return pre_result

    cfg = current_app.config
    ttl_seconds = max(1, int(cfg.get("MIDTRANS_SNAP_LOCK_TTL", SNAP_INFLIGHT_TTL_SECONDS)))
    wait_seconds = max(0.05, float(cfg.get("MIDTRANS_SNAP_LOCK_WAIT_SECONDS", SNAP_INFLIGHT_WAIT_SECONDS)))
    poll_interval = max(0.02, float(cfg.get("MIDTRANS_SNAP_LOCK_POLL_INTERVAL", SNAP_INFLIGHT_POLL_INTERVAL)))

    try:
        redis_client = get_snap_redis_client(current_app)
    except SnapLockUnavailableError:
        logging.warning("MIDTRANS SNAP REDIS UNAVAILABLE: order_id=%s", order_id)
        return (
            "redis_unavailable",
            503,
            "Sesi pembayaran sementara belum dapat disiapkan. Silakan coba kembali sesaat lagi.",
            None,
            None,
        )

    lock_key = get_snap_inflight_lock_key(order_id)
    owner_token = secrets.token_urlsafe(24)

    try:
        acquired = _acquire_snap_inflight_lock(redis_client, lock_key, owner_token, ttl_seconds)
    except SnapLockUnavailableError:
        logging.warning("MIDTRANS SNAP REDIS ACQUIRE FAILED: order_id=%s", order_id)
        return (
            "redis_unavailable",
            503,
            "Sesi pembayaran sementara belum dapat disiapkan. Silakan coba kembali sesaat lagi.",
            None,
            None,
        )

    if not acquired:
        deadline = time.monotonic() + wait_seconds
        while time.monotonic() < deadline:
            remaining = deadline - time.monotonic()
            time.sleep(min(poll_interval, max(0.01, remaining)))

            poll_result, _ = _inspect_snap_state_and_payload(
                order_id, user_id, finish_url=finish_url, build_payload=False, in_flight_conflict=True
            )
            if poll_result is not None:
                return poll_result

            try:
                acquired = _acquire_snap_inflight_lock(redis_client, lock_key, owner_token, ttl_seconds)
            except SnapLockUnavailableError:
                logging.warning("MIDTRANS SNAP REDIS WAIT FAILED: order_id=%s", order_id)
                return (
                    "redis_unavailable",
                    503,
                    "Sesi pembayaran sementara belum dapat disiapkan. Silakan coba kembali sesaat lagi.",
                    None,
                    None,
                )
            if acquired:
                break

    if not acquired:
        logging.warning("MIDTRANS SNAP INFLIGHT BUSY TIMEOUT: order_id=%s", order_id)
        return (
            "busy",
            409,
            "Sesi pembayaran sedang disiapkan oleh permintaan sebelumnya. Silakan tunggu sebentar lalu coba lagi.",
            None,
            None,
        )

    try:
        ready_result, snap_payload = _inspect_snap_state_and_payload(
            order_id, user_id, finish_url=finish_url, build_payload=True, in_flight_conflict=True
        )
        if ready_result is not None:
            return ready_result

        # Pastikan kepemilikan lock masih valid tepat sebelum mengirim HTTP request ke Midtrans.
        try:
            if not _renew_snap_inflight_lock(redis_client, lock_key, owner_token, ttl_seconds):
                logging.warning("MIDTRANS SNAP LOCK LOST BEFORE HTTP: order_id=%s", order_id)
                return (
                    "busy",
                    409,
                    "Sesi pembayaran sedang diproses oleh permintaan lain. Silakan coba kembali sesaat lagi.",
                    None,
                    None,
                )
        except SnapLockUnavailableError:
            logging.warning("MIDTRANS SNAP REDIS RENEW FAILED BEFORE HTTP: order_id=%s", order_id)
            return (
                "redis_unavailable",
                503,
                "Sesi pembayaran sementara belum dapat disiapkan. Silakan coba kembali sesaat lagi.",
                None,
                None,
            )

        try:
            snap_data, lease_state = _create_snap_with_lease_heartbeat(
                redis_client=redis_client,
                lock_key=lock_key,
                owner_token=owner_token,
                ttl_seconds=ttl_seconds,
                server_key=server_key,
                is_production=is_production,
                finish_url=finish_url,
                payload=snap_payload,
            )
        except MidtransServiceError as exc:
            db.session.rollback()
            return ("midtrans_error", 502, f"{exc} Silakan coba kembali beberapa saat lagi.", None, None)

        if lease_state["lost"] or lease_state["redis_failed"]:
            logging.warning(
                "MIDTRANS SNAP LEASE ISSUE DURING HTTP: order_id=%s, lost=%s, redis_failed=%s",
                order_id,
                lease_state["lost"],
                lease_state["redis_failed"],
            )

        return save_snap_token_locked(
            order_id=order_id,
            user_id=user_id,
            snap_token=snap_data["token"],
            snap_redirect_url=snap_data.get("redirect_url"),
        )
    except MidtransServiceError as exc:
        db.session.rollback()
        return ("midtrans_error", 400, str(exc), None, None)
    finally:
        _release_snap_inflight_lock(redis_client, lock_key, owner_token)


def save_snap_token_locked(order_id, user_id, snap_token, snap_redirect_url=None):
    """Simpan Snap Token secara atomik dengan lock Order -> Payment -> OrderCancellationRequest."""
    try:
        order = (
            Order.query
            .filter_by(id=order_id, user_id=user_id)
            .with_for_update()
            .first()
        )
        if order is None:
            db.session.rollback()
            logging.warning(
                "MIDTRANS SNAP SAVE SKIPPED (ORDER NOT FOUND): order_id=%s",
                order_id,
            )
            return ("error", 404, "Pesanan tidak ditemukan.", None, None)

        payment = (
            Payment.query
            .filter_by(order_id=order.id, user_id=user_id)
            .with_for_update()
            .first()
        )
        if payment is None:
            db.session.rollback()
            logging.warning(
                "MIDTRANS SNAP SAVE SKIPPED (PAYMENT NOT FOUND): order_id=%s",
                order_id,
            )
            return ("error", 404, "Data pembayaran tidak ditemukan.", None, None)

        pending_cancel = (
            OrderCancellationRequest.query
            .filter_by(order_id=order.id, status="Menunggu Persetujuan")
            .with_for_update()
            .first()
        )

        err = _snap_state_error_response(
            order, payment, pending_cancel, in_flight_conflict=True
        )
        if err is not None:
            db.session.rollback()
            if err[0] == "conflict":
                logging.warning(
                    "MIDTRANS ORPHAN SNAP TOKEN DISCARDED: order_id=%s, order_status=%s, payment_status=%s, pending_cancel=%s",
                    order_id,
                    order.status,
                    payment.status,
                    pending_cancel is not None,
                )
            else:
                logging.warning(
                    "MIDTRANS SNAP SAVE REJECTED (METHOD MISMATCH): order_id=%s, method=%s",
                    order_id,
                    payment.method,
                )
            return err

        if payment.snap_token:
            existing_token = payment.snap_token
            existing_redirect = payment.snap_redirect_url
            db.session.rollback()
            logging.info(
                "MIDTRANS SNAP CONCURRENT TOKEN REUSED: order_id=%s",
                order_id,
            )
            return ("reused", 200, None, existing_token, existing_redirect)

        payment.snap_token = snap_token
        payment.snap_redirect_url = snap_redirect_url
        db.session.commit()
        logging.info(
            "MIDTRANS SNAP TOKEN SAVED: order_id=%s",
            order_id,
        )
        return ("saved", 200, None, payment.snap_token, payment.snap_redirect_url)

    except Exception:
        db.session.rollback()
        logging.exception(
            "MIDTRANS SNAP TOKEN SAVE FAILED: order_id=%s",
            order_id,
        )
        return (
            "error",
            500,
            "Sesi pembayaran gagal disimpan. Silakan coba kembali.",
            None,
            None,
        )


def verify_midtrans_signature(payload, server_key):
    """Verifikasi signature SHA-512 webhook Midtrans secara constant-time."""
    if not isinstance(payload, dict) or not server_key:
        return False

    order_id = payload.get("order_id")
    status_code = payload.get("status_code")
    gross_amount = payload.get("gross_amount")
    signature_key = payload.get("signature_key")

    if any(
        value is None or str(value).strip() == ""
        for value in (order_id, status_code, gross_amount, signature_key)
    ):
        return False

    raw = f"{order_id}{status_code}{gross_amount}{server_key}"
    expected_signature = hashlib.sha512(raw.encode("utf-8")).hexdigest()
    return hmac.compare_digest(
        expected_signature.lower(),
        str(signature_key).strip().lower(),
    )


def parse_gross_amount(raw_amount):
    """Konversi gross_amount notifikasi menjadi Decimal nonnegatif yang valid."""
    if raw_amount is None or isinstance(raw_amount, bool):
        raise ValueError("Nominal transaksi kosong.")
    try:
        amount = Decimal(str(raw_amount).strip())
    except (InvalidOperation, ValueError) as exc:
        raise ValueError("Format nominal transaksi tidak valid.") from exc
    if not amount.is_finite() or amount <= 0:
        raise ValueError("Nominal transaksi harus lebih dari nol.")
    return amount


def map_midtrans_status(transaction_status, fraud_status=None):
    """Petakan transaction_status Midtrans ke status internal ITCorner."""
    tx_status = (transaction_status or "").strip().lower()
    fraud = (fraud_status or "").strip().lower()

    if tx_status == "settlement":
        return ("Disetujui", "Diproses", "approved")

    if tx_status == "capture":
        if fraud in ("", "accept"):
            return ("Disetujui", "Diproses", "approved")
        if fraud == "challenge":
            return ("Menunggu Approval", "Menunggu Pembayaran", "challenge")
        return ("Ditolak", "Dibatalkan", "rejected")

    if tx_status == "pending":
        return ("Menunggu Pembayaran", "Menunggu Pembayaran", "pending")

    if tx_status in ("deny", "failure"):
        return ("Ditolak", "Dibatalkan", "rejected")

    if tx_status in ("cancel", "expire"):
        return ("Dibatalkan", "Dibatalkan", "cancelled")

    raise ValueError(f"Status transaksi Midtrans tidak dikenal: {tx_status}")


def _restore_stock_once_from_gateway(order, payment):
    """Kembalikan stok tepat satu kali jika belum pernah dikembalikan oleh pembatalan/gateway."""
    if payment.stock_restored_by_gateway:
        return False

    already_restored_cancel = (
        OrderCancellationRequest.query
        .filter_by(order_id=order.id, stock_restored=True)
        .first()
    )
    if already_restored_cancel is not None:
        payment.stock_restored_by_gateway = True
        return False

    product_quantities = {}
    for item in order.items:
        product_quantities[item.product_id] = (
            product_quantities.get(item.product_id, 0) + (item.quantity or 0)
        )

    if product_quantities:
        products = (
            Product.query
            .filter(Product.id.in_(list(product_quantities.keys())))
            .order_by(Product.id.asc())
            .with_for_update()
            .all()
        )
        product_map = {product.id: product for product in products}
        for product_id, qty in product_quantities.items():
            product = product_map.get(product_id)
            if product is not None and qty > 0:
                product.stock += qty

    payment.stock_restored_by_gateway = True
    return True


def _midtrans_status_rank(transaction_status, fraud_status=None):
    """Peringkat monotonik status Midtrans untuk mencegah downgrade notifikasi terlambat."""
    tx_status = (transaction_status or "").strip().lower()
    fraud = (fraud_status or "").strip().lower()

    if tx_status == "settlement":
        return 40
    if tx_status == "capture":
        if fraud in ("", "accept"):
            return 30
        if fraud == "challenge":
            return 20
        return 0
    if tx_status == "pending":
        return 10
    return 0


def _existing_payment_rank(payment):
    """Hitung peringkat status pembayaran saat ini berdasarkan status internal dan Midtrans."""
    if payment.status in ("Disetujui", "Perlu Rekonsiliasi"):
        existing_tx_status = (payment.midtrans_transaction_status or "").strip().lower()
        if existing_tx_status == "settlement":
            return 40
        return 30
    if payment.status == "Menunggu Approval":
        return 20
    if payment.status == "Menunggu Pembayaran":
        return 10
    return 0


def _apply_midtrans_metadata(payment, tx_id, tx_status, payment_type, fraud_status, now):
    """Perbarui metadata transaksi Midtrans tanpa menghapus ID transaksi yang sudah ada."""
    if tx_id:
        payment.midtrans_transaction_id = tx_id
    payment.midtrans_transaction_status = tx_status
    if payment_type:
        payment.midtrans_payment_type = payment_type
    if fraud_status is not None:
        payment.midtrans_fraud_status = fraud_status
    payment.midtrans_notified_at = now


def _snapshot_order_payment_state(order, payment):
    return {
        "order_status": order.status,
        "payment_status": payment.status,
        "midtrans_transaction_status": payment.midtrans_transaction_status,
        "midtrans_payment_type": payment.midtrans_payment_type,
        "midtrans_transaction_id": payment.midtrans_transaction_id,
    }


def _apply_midtrans_status_locked(
    expected_order_id,
    payload,
    expected_user_id=None,
    require_currency=False,
    strict_transaction_id=False,
    log_prefix="MIDTRANS WEBHOOK",
):
    """Validasi payload dan terapkan transisi status Midtrans secara atomik (Order -> Payment -> Cancellation -> Product)."""
    if not isinstance(payload, dict):
        return (400, "invalid_payload", "Payload JSON tidak valid.", None, False)

    target_order_id = str(expected_order_id or "").strip()
    payload_order_id = str(payload.get("order_id") or "").strip()
    if not target_order_id or payload_order_id != target_order_id:
        logging.warning(
            "%s ORDER ID MISMATCH: expected=%s, received=%s",
            log_prefix,
            target_order_id or "-",
            payload_order_id or "-",
        )
        return (400, "invalid_payload", "Order ID transaksi tidak sesuai dengan pesanan.", None, False)

    currency_raw = payload.get("currency")
    if require_currency or currency_raw is not None:
        currency = str(currency_raw or "").strip().upper()
        if currency != "IDR":
            logging.warning(
                "%s INVALID CURRENCY: order_id=%s, currency=%s",
                log_prefix,
                target_order_id,
                currency or "-",
            )
            return (400, "invalid_payload", "Mata uang transaksi Midtrans harus IDR.", None, False)

    try:
        gross_amount = parse_gross_amount(payload.get("gross_amount"))
        target_payment_status, target_order_status, outcome = map_midtrans_status(
            payload.get("transaction_status"),
            payload.get("fraud_status"),
        )
    except ValueError as exc:
        logging.warning(
            "%s INVALID PAYLOAD: order_id=%s (%s)",
            log_prefix,
            target_order_id,
            exc,
        )
        return (400, "invalid_payload", str(exc), None, False)

    tx_id = str(payload.get("transaction_id") or "").strip()[:100] or None
    tx_status = str(payload.get("transaction_status") or "").strip().lower()[:50]
    payment_type = str(payload.get("payment_type") or "").strip()[:50] or None
    fraud_status = str(payload.get("fraud_status") or "").strip().lower()[:30] or None

    try:
        # Urutan lock konsisten: Order -> Payment -> OrderCancellationRequest -> Product
        order_query = Order.query.filter_by(id=target_order_id)
        if expected_user_id is not None:
            order_query = order_query.filter_by(user_id=expected_user_id)
        order = order_query.with_for_update().first()
        if not order:
            db.session.rollback()
            logging.warning("%s UNKNOWN ORDER: order_id=%s", log_prefix, target_order_id)
            return (404, "not_found", "Pesanan tidak ditemukan.", None, False)

        payment = (
            Payment.query
            .filter_by(order_id=order.id, user_id=order.user_id)
            .with_for_update()
            .first()
        )
        if not payment:
            db.session.rollback()
            logging.warning("%s PAYMENT NOT FOUND: order_id=%s", log_prefix, target_order_id)
            return (404, "not_found", "Pembayaran tidak ditemukan.", None, False)

        if payment.method != MIDTRANS_PAYMENT_METHOD:
            db.session.rollback()
            logging.warning(
                "%s METHOD MISMATCH: order_id=%s, method=%s",
                log_prefix,
                target_order_id,
                payment.method,
            )
            return (400, "invalid_method", "Metode pembayaran pesanan bukan Midtrans Snap.", None, False)

        if gross_amount != order.total_amount or gross_amount != payment.amount_num:
            db.session.rollback()
            logging.warning(
                "%s AMOUNT MISMATCH: order_id=%s",
                log_prefix,
                target_order_id,
            )
            return (400, "amount_mismatch", "Nominal transaksi tidak sesuai dengan pesanan.", None, False)

        pending_cancel = (
            OrderCancellationRequest.query
            .filter_by(order_id=order.id, status="Menunggu Persetujuan")
            .with_for_update()
            .first()
        )

        is_verified = payment.status in ("Disetujui", "Perlu Rekonsiliasi")
        existing_rank = _existing_payment_rank(payment)
        incoming_rank = _midtrans_status_rank(tx_status, fraud_status)
        now = datetime.now(timezone.utc).replace(tzinfo=None)

        # 1. Metadata transaksi yang sudah tersimpan tidak boleh ditimpa ID transaksi berbeda.
        tx_id_mismatch = (
            bool(payment.midtrans_transaction_id)
            and (
                (bool(tx_id) and tx_id != payment.midtrans_transaction_id)
                or (strict_transaction_id and not tx_id)
            )
            and (is_verified or strict_transaction_id)
        )
        if tx_id_mismatch:
            db.session.rollback()
            logging.warning(
                "%s TRANSACTION ID MISMATCH: order_id=%s, existing_tx_id=%s, incoming_tx_id=%s",
                log_prefix,
                target_order_id,
                payment.midtrans_transaction_id,
                tx_id or "-",
            )
            return (
                400,
                "transaction_id_mismatch",
                "ID transaksi Midtrans tidak sesuai dengan transaksi yang tersimpan.",
                None,
                False,
            )

        # 2. Transaksi yang sudah Disetujui / Perlu Rekonsiliasi bersikap monotonik dan idempoten:
        #    capture -> settlement diizinkan; settlement -> capture/pending/gagal diblokir; duplikat diabaikan.
        if is_verified:
            if incoming_rank > existing_rank:
                _apply_midtrans_metadata(
                    payment, tx_id, tx_status, payment_type, fraud_status, now
                )
                db.session.commit()
                logging.info(
                    "%s UPGRADED TO SETTLEMENT: order_id=%s, payment_status=%s",
                    log_prefix,
                    target_order_id,
                    payment.status,
                )
                return (
                    200,
                    "updated",
                    "Status transaksi Midtrans diperbarui menjadi settlement.",
                    _snapshot_order_payment_state(order, payment),
                    True,
                )

            snapshot = _snapshot_order_payment_state(order, payment)
            db.session.rollback()
            logging.info(
                "%s IDEMPOTENT/NON-DOWNGRADE: order_id=%s, payment_status=%s, existing_tx_status=%s, incoming_tx_status=%s",
                log_prefix,
                target_order_id,
                payment.status,
                payment.midtrans_transaction_status,
                tx_status,
            )
            return (200, "idempotent", "Pembayaran sudah diverifikasi sebelumnya.", snapshot, False)

        # 3. Pesanan yang sudah Dibatalkan tidak boleh aktif kembali akibat callback/polling terlambat.
        #    Jika pembayaran berhasil (settlement/capture accept), tandai Perlu Rekonsiliasi dan simpan metadata.
        if order.status == "Dibatalkan":
            if outcome == "approved":
                _apply_midtrans_metadata(
                    payment, tx_id, tx_status, payment_type, fraud_status, now
                )
                payment.status = "Perlu Rekonsiliasi"
                db.session.commit()
                logging.warning(
                    "%s RECONCILIATION REQUIRED: order_id=%s, tx_status=%s, tx_id=%s",
                    log_prefix,
                    target_order_id,
                    tx_status,
                    tx_id or "-",
                )
                return (
                    200,
                    "reconciliation_required",
                    "Pembayaran berhasil setelah pesanan dibatalkan; status pembayaran ditandai Perlu Rekonsiliasi.",
                    _snapshot_order_payment_state(order, payment),
                    True,
                )

            snapshot = _snapshot_order_payment_state(order, payment)
            db.session.rollback()
            logging.warning(
                "%s IGNORED FOR CANCELLED ORDER: order_id=%s, tx_status=%s",
                log_prefix,
                target_order_id,
                tx_status,
            )
            return (200, "idempotent", "Pesanan sudah dibatalkan; status tidak diubah.", snapshot, False)

        # 4. Cegah regresi status pada pesanan belum disetujui (mis. Menunggu Approval -> pending,
        #    atau Ditolak/Dibatalkan saat pending_cancel -> pending/challenge).
        if (
            outcome in ("pending", "challenge")
            and payment.status in ("Ditolak", "Dibatalkan")
        ) or (
            outcome == "pending"
            and payment.status == "Menunggu Approval"
        ):
            snapshot = _snapshot_order_payment_state(order, payment)
            db.session.rollback()
            logging.info(
                "%s IGNORED STALE REGRESSION: order_id=%s, payment_status=%s, incoming_tx_status=%s",
                log_prefix,
                target_order_id,
                payment.status,
                tx_status,
            )
            return (
                200,
                "idempotent",
                "Status lama diabaikan; status pembayaran tidak diturunkan.",
                snapshot,
                False,
            )

        prev_order_status = order.status
        prev_payment_status = payment.status
        prev_tx_status = payment.midtrans_transaction_status

        _apply_midtrans_metadata(
            payment, tx_id, tx_status, payment_type, fraud_status, now
        )

        # 5. Jika sedang ada permintaan pembatalan pending Admin, perbarui status Payment
        #    tetapi tahan Order.status dan jangan mengembalikan stok ganda sebelum Admin memutuskan.
        if pending_cancel is not None:
            payment.status = target_payment_status
            db.session.commit()
            logging.warning(
                "%s WITH PENDING CANCELLATION: order_id=%s, tx_status=%s, pay_status=%s",
                log_prefix,
                target_order_id,
                tx_status,
                payment.status,
            )
            changed = (
                payment.status != prev_payment_status
                or payment.midtrans_transaction_status != prev_tx_status
            )
            return (
                200,
                "updated" if changed else "idempotent",
                "Status pembayaran diperbarui; keputusan akhir pesanan menunggu peninjauan pembatalan Admin.",
                _snapshot_order_payment_state(order, payment),
                changed,
            )

        payment.status = target_payment_status
        order.status = target_order_status

        if outcome in ("cancelled", "rejected"):
            _restore_stock_once_from_gateway(order, payment)

        db.session.commit()
        logging.info(
            "%s PROCESSED: order_id=%s, tx_status=%s, outcome=%s",
            log_prefix,
            target_order_id,
            tx_status,
            outcome,
        )
        changed = (
            order.status != prev_order_status
            or payment.status != prev_payment_status
            or payment.midtrans_transaction_status != prev_tx_status
        )
        return (
            200,
            "updated" if changed else "idempotent",
            "Status pembayaran berhasil disinkronkan dari Midtrans.",
            _snapshot_order_payment_state(order, payment),
            changed,
        )

    except Exception:
        db.session.rollback()
        logging.exception("%s PROCESSING ERROR: order_id=%s", log_prefix, target_order_id)
        return (500, "internal_error", "Terjadi kesalahan saat memproses status pembayaran.", None, False)


def apply_midtrans_notification(payload, server_key):
    """Validasi dan terapkan notifikasi webhook Midtrans secara atomik dan idempoten."""
    if not isinstance(payload, dict):
        return (400, "Payload JSON tidak valid.")

    if not server_key:
        logging.warning("MIDTRANS WEBHOOK REJECTED: server key belum dikonfigurasi.")
        return (503, "Layanan Midtrans belum dikonfigurasi.")

    order_id = str(payload.get("order_id") or "").strip()

    if not verify_midtrans_signature(payload, server_key):
        logging.warning(
            "MIDTRANS WEBHOOK INVALID SIGNATURE: order_id=%s",
            order_id or "-",
        )
        return (403, "Signature notifikasi tidak valid.")

    status_code, _, message, _, _ = _apply_midtrans_status_locked(
        expected_order_id=order_id,
        payload=payload,
        expected_user_id=None,
        require_currency=False,
        strict_transaction_id=False,
        log_prefix="MIDTRANS WEBHOOK",
    )
    if status_code == 500:
        return (500, "Terjadi kesalahan saat memproses notifikasi.")
    return (status_code, message)


def _inspect_status_poll_precheck(order_id, user_id):
    """Periksa kepemilikan order/payment dan tutup transaksi baca sebelum HTTP outbound."""
    try:
        order = Order.query.filter_by(id=order_id, user_id=user_id).first()
        if order is None:
            return (404, "not_found", "Pesanan tidak ditemukan.", None)

        payment = Payment.query.filter_by(order_id=order.id, user_id=user_id).first()
        if payment is None:
            return (404, "not_found", "Data pembayaran tidak ditemukan.", None)

        if payment.method != MIDTRANS_PAYMENT_METHOD:
            return (400, "invalid_method", "Pesanan ini tidak menggunakan metode Midtrans Snap.", None)

        return (None, None, None, _snapshot_order_payment_state(order, payment))
    finally:
        db.session.rollback()


def poll_and_sync_midtrans_status(
    order_id,
    user_id,
    server_key,
    is_production=False,
    timeout=10,
):
    """Periksa status transaksi ke Midtrans Core Status API dan sinkronkan ke DB dengan cooldown Redis."""
    err_code, err_outcome, err_msg, pre_snapshot = _inspect_status_poll_precheck(
        order_id=order_id,
        user_id=user_id,
    )
    if err_code is not None:
        return (err_code, err_outcome, err_msg, None, False)

    cfg = current_app.config
    cooldown_seconds = max(
        1,
        int(cfg.get("MIDTRANS_STATUS_POLL_COOLDOWN_SECONDS", STATUS_POLL_COOLDOWN_SECONDS)),
    )
    cooldown_key = f"{STATUS_POLL_COOLDOWN_PREFIX}{order_id}"

    try:
        redis_client = get_snap_redis_client(current_app)
        if redis_client is None:
            raise SnapLockUnavailableError("Redis cooldown tidak tersedia.")
        acquired = bool(redis_client.set(cooldown_key, "1", nx=True, ex=cooldown_seconds))
    except (SnapLockUnavailableError, RedisError):
        logging.warning("MIDTRANS POLL REDIS UNAVAILABLE: order_id=%s", order_id)
        return (
            503,
            "redis_unavailable",
            "Layanan pemeriksaan status sementara belum tersedia. Silakan coba kembali sesaat lagi.",
            pre_snapshot,
            False,
        )

    if not acquired:
        logging.info("MIDTRANS POLL COOLDOWN ACTIVE: order_id=%s", order_id)
        return (
            429,
            "cooldown",
            "Pemeriksaan status baru saja dilakukan. Silakan tunggu beberapa detik sebelum mencoba lagi.",
            pre_snapshot,
            False,
        )

    try:
        payload = fetch_midtrans_transaction_status(
            order_id=order_id,
            server_key=server_key,
            is_production=is_production,
            timeout=timeout,
        )
    except MidtransStatusTimeoutError:
        return (
            504,
            "timeout",
            "Koneksi ke Midtrans timeout saat memeriksa status. Pembayaran Anda tidak diubah; silakan coba kembali.",
            pre_snapshot,
            False,
        )
    except MidtransServiceError as exc:
        return (
            502,
            "midtrans_error",
            f"{exc} Pembayaran Anda tidak diubah; silakan coba kembali sesaat lagi.",
            pre_snapshot,
            False,
        )

    if payload.get("_not_found"):
        return (
            200,
            "not_found_at_gateway",
            "Transaksi belum tercatat di Midtrans. Silakan selesaikan pembayaran melalui popup Midtrans Snap.",
            pre_snapshot,
            False,
        )

    return _apply_midtrans_status_locked(
        expected_order_id=order_id,
        payload=payload,
        expected_user_id=user_id,
        require_currency=True,
        strict_transaction_id=True,
        log_prefix="MIDTRANS POLL",
    )
