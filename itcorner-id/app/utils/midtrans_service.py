import hashlib
import hmac
import logging
from datetime import datetime, timezone
from decimal import Decimal, InvalidOperation

import requests
from flask import current_app

from app.extensions import db
from app.models import (
    Order,
    OrderCancellationRequest,
    Payment,
    Product,
)

MIDTRANS_PAYMENT_METHOD = "Midtrans Snap"

SANDBOX_SNAP_API_URL = "https://app.sandbox.midtrans.com/snap/v1/transactions"
PRODUCTION_SNAP_API_URL = "https://app.midtrans.com/snap/v1/transactions"

SANDBOX_SNAP_JS_URL = "https://app.sandbox.midtrans.com/snap/snap.js"
PRODUCTION_SNAP_JS_URL = "https://app.midtrans.com/snap/snap.js"


class MidtransServiceError(Exception):
    """Error aman ketika komunikasi ke Midtrans Snap API gagal."""


def is_midtrans_available(config=None):
    """Pastikan Midtrans diaktifkan dan credential Sandbox/Prod tersedia."""
    cfg = config if config is not None else current_app.config
    enabled = bool(cfg.get("MIDTRANS_ENABLED"))
    server_key = (cfg.get("MIDTRANS_SERVER_KEY") or "").strip()
    client_key = (cfg.get("MIDTRANS_CLIENT_KEY") or "").strip()
    return enabled and bool(server_key) and bool(client_key)


def get_midtrans_snap_api_url(is_production=False):
    return PRODUCTION_SNAP_API_URL if is_production else SANDBOX_SNAP_API_URL


def get_midtrans_snap_js_url(is_production=False):
    return PRODUCTION_SNAP_JS_URL if is_production else SANDBOX_SNAP_JS_URL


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
):
    """Minta Snap Token ke Midtrans API melalui backend tanpa membocorkan key."""
    if not server_key:
        raise MidtransServiceError("Konfigurasi Server Key Midtrans belum tersedia.")

    api_url = get_midtrans_snap_api_url(is_production=is_production)
    payload = build_snap_payload(order, user, finish_url=finish_url)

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
        logging.warning("MIDTRANS SNAP TIMEOUT: order_id=%s", order.id)
        raise MidtransServiceError("Koneksi ke Midtrans timeout.") from exc
    except requests.RequestException as exc:
        logging.warning(
            "MIDTRANS SNAP REQUEST ERROR: order_id=%s (%s)",
            order.id,
            type(exc).__name__,
        )
        raise MidtransServiceError("Gagal menghubungi layanan Midtrans.") from exc

    if response.status_code < 200 or response.status_code >= 300:
        logging.warning(
            "MIDTRANS SNAP HTTP ERROR: order_id=%s, status_code=%s",
            order.id,
            response.status_code,
        )
        raise MidtransServiceError("Midtrans menolak pembuatan transaksi Snap.")

    try:
        data = response.json()
    except ValueError as exc:
        logging.warning("MIDTRANS SNAP INVALID JSON: order_id=%s", order.id)
        raise MidtransServiceError("Respons Midtrans tidak valid.") from exc

    token = (data.get("token") or "").strip()
    redirect_url = (data.get("redirect_url") or "").strip() or None
    if not token:
        logging.warning("MIDTRANS SNAP MISSING TOKEN: order_id=%s", order.id)
        raise MidtransServiceError("Snap Token tidak diterima dari Midtrans.")

    return {
        "token": token,
        "redirect_url": redirect_url,
    }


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

    try:
        gross_amount = parse_gross_amount(payload.get("gross_amount"))
        target_payment_status, target_order_status, outcome = map_midtrans_status(
            payload.get("transaction_status"),
            payload.get("fraud_status"),
        )
    except ValueError as exc:
        logging.warning(
            "MIDTRANS WEBHOOK INVALID PAYLOAD: order_id=%s (%s)",
            order_id or "-",
            exc,
        )
        return (400, str(exc))

    tx_id = str(payload.get("transaction_id") or "").strip()[:100] or None
    tx_status = str(payload.get("transaction_status") or "").strip().lower()[:50]
    payment_type = str(payload.get("payment_type") or "").strip()[:50] or None
    fraud_status = str(payload.get("fraud_status") or "").strip().lower()[:30] or None

    try:
        # Urutan lock konsisten: Order -> Payment -> OrderCancellationRequest -> Product
        order = (
            Order.query
            .filter_by(id=order_id)
            .with_for_update()
            .first()
        )
        if not order:
            db.session.rollback()
            logging.warning("MIDTRANS WEBHOOK UNKNOWN ORDER: order_id=%s", order_id)
            return (404, "Pesanan tidak ditemukan.")

        payment = (
            Payment.query
            .filter_by(order_id=order.id, user_id=order.user_id)
            .with_for_update()
            .first()
        )
        if not payment:
            db.session.rollback()
            logging.warning("MIDTRANS WEBHOOK PAYMENT NOT FOUND: order_id=%s", order_id)
            return (404, "Pembayaran tidak ditemukan.")

        if payment.method != MIDTRANS_PAYMENT_METHOD:
            db.session.rollback()
            logging.warning(
                "MIDTRANS WEBHOOK METHOD MISMATCH: order_id=%s, method=%s",
                order_id,
                payment.method,
            )
            return (400, "Metode pembayaran pesanan bukan Midtrans Snap.")

        if gross_amount != order.total_amount or gross_amount != payment.amount_num:
            db.session.rollback()
            logging.warning(
                "MIDTRANS WEBHOOK AMOUNT MISMATCH: order_id=%s",
                order_id,
            )
            return (400, "Nominal transaksi tidak sesuai dengan pesanan.")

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

        # 1. Metadata transaksi yang sudah terverifikasi tidak boleh ditimpa ID transaksi berbeda.
        if (
            is_verified
            and payment.midtrans_transaction_id
            and tx_id
            and tx_id != payment.midtrans_transaction_id
        ):
            db.session.rollback()
            logging.warning(
                "MIDTRANS WEBHOOK TRANSACTION ID MISMATCH: order_id=%s, existing_tx_id=%s, incoming_tx_id=%s",
                order_id,
                payment.midtrans_transaction_id,
                tx_id,
            )
            return (
                400,
                "ID transaksi Midtrans tidak sesuai dengan transaksi yang telah terverifikasi.",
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
                    "MIDTRANS WEBHOOK UPGRADED TO SETTLEMENT: order_id=%s, payment_status=%s",
                    order_id,
                    payment.status,
                )
                return (200, "Status transaksi Midtrans diperbarui menjadi settlement.")

            db.session.rollback()
            logging.info(
                "MIDTRANS WEBHOOK IDEMPOTENT/NON-DOWNGRADE: order_id=%s, payment_status=%s, existing_tx_status=%s, incoming_tx_status=%s",
                order_id,
                payment.status,
                payment.midtrans_transaction_status,
                tx_status,
            )
            return (200, "Pembayaran sudah diverifikasi sebelumnya.")

        # 3. Pesanan yang sudah Dibatalkan tidak boleh aktif kembali akibat webhook terlambat.
        #    Jika pembayaran berhasil (settlement/capture accept), tandai Perlu Rekonsiliasi dan simpan metadata.
        if order.status == "Dibatalkan":
            if outcome == "approved":
                _apply_midtrans_metadata(
                    payment, tx_id, tx_status, payment_type, fraud_status, now
                )
                payment.status = "Perlu Rekonsiliasi"
                db.session.commit()
                logging.warning(
                    "MIDTRANS WEBHOOK RECONCILIATION REQUIRED: order_id=%s, tx_status=%s, tx_id=%s",
                    order_id,
                    tx_status,
                    tx_id or "-",
                )
                return (
                    200,
                    "Pembayaran berhasil setelah pesanan dibatalkan; status pembayaran ditandai Perlu Rekonsiliasi.",
                )

            db.session.rollback()
            logging.warning(
                "MIDTRANS WEBHOOK IGNORED FOR CANCELLED ORDER: order_id=%s, tx_status=%s",
                order_id,
                tx_status,
            )
            return (200, "Pesanan sudah dibatalkan; status tidak diubah.")

        # 4. Cegah regresi status pada pesanan belum disetujui (mis. Menunggu Approval -> pending,
        #    atau Ditolak/Dibatalkan saat pending_cancel -> pending/challenge).
        if (
            outcome in ("pending", "challenge")
            and payment.status in ("Ditolak", "Dibatalkan")
        ) or (
            outcome == "pending"
            and payment.status == "Menunggu Approval"
        ):
            db.session.rollback()
            logging.info(
                "MIDTRANS WEBHOOK IGNORED STALE REGRESSION: order_id=%s, payment_status=%s, incoming_tx_status=%s",
                order_id,
                payment.status,
                tx_status,
            )
            return (200, "Notifikasi lama diabaikan; status pembayaran tidak diturunkan.")

        _apply_midtrans_metadata(
            payment, tx_id, tx_status, payment_type, fraud_status, now
        )

        # 5. Jika sedang ada permintaan pembatalan pending Admin, perbarui status Payment
        #    tetapi tahan Order.status dan jangan mengembalikan stok ganda sebelum Admin memutuskan.
        if pending_cancel is not None:
            payment.status = target_payment_status
            db.session.commit()
            logging.warning(
                "MIDTRANS WEBHOOK WITH PENDING CANCELLATION: order_id=%s, tx_status=%s, pay_status=%s",
                order_id,
                tx_status,
                payment.status,
            )
            return (
                200,
                "Notifikasi dicatat; keputusan akhir pesanan menunggu peninjauan pembatalan Admin.",
            )

        payment.status = target_payment_status
        order.status = target_order_status

        if outcome in ("cancelled", "rejected"):
            _restore_stock_once_from_gateway(order, payment)

        db.session.commit()
        logging.info(
            "MIDTRANS WEBHOOK PROCESSED: order_id=%s, tx_status=%s, outcome=%s",
            order_id,
            tx_status,
            outcome,
        )
        return (200, "Notifikasi pembayaran berhasil diproses.")

    except Exception:
        db.session.rollback()
        logging.exception("MIDTRANS WEBHOOK PROCESSING ERROR: order_id=%s", order_id)
        return (500, "Terjadi kesalahan saat memproses notifikasi.")
