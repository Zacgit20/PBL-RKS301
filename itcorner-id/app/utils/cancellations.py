from datetime import datetime, timedelta, timezone
import logging

import click

from app.extensions import db
from app.models import (
    Order,
    OrderCancellationRequest,
    Payment,
    PaymentProof,
    Product,
)

CANCELLATION_REASON_CATEGORIES = (
    "Berubah pikiran",
    "Salah memilih produk",
    "Ingin mengganti pesanan",
    "Lainnya",
)

AUTO_CANCEL_WINDOW = timedelta(minutes=15)

MANUAL_PAYMENT_METHODS = (
    "Transfer BCA",
    "Transfer Mandiri",
    "Transfer BRI",
)
MANUAL_PAYMENT_EXPIRY_WINDOW = timedelta(hours=24)
MANUAL_EXPIRY_REASON_CATEGORY = "Pembayaran Kedaluwarsa"
MANUAL_EXPIRY_REASON_DETAIL = (
    "Pesanan transfer manual melewati batas waktu pembayaran dan dibatalkan otomatis."
)


def _normalize_dt(dt):
    """Samakan datetime naive/aware ke naive UTC agar aman dibandingkan."""
    if dt is None:
        return None
    if dt.tzinfo is not None:
        return dt.astimezone(timezone.utc).replace(tzinfo=None)
    return dt


def evaluate_cancellation_eligibility(order, payment=None, latest_cancel=None, now=None):
    """Tentukan kelayakan pembatalan pesanan berdasarkan status dan batas 15 menit."""
    if order is None:
        return {
            "can_cancel": False,
            "mode": "blocked",
            "window_expired": False,
            "deadline_at": None,
            "reason": "Pesanan tidak ditemukan.",
        }

    if order.status == "Dibatalkan":
        return {
            "can_cancel": False,
            "mode": "blocked",
            "window_expired": False,
            "deadline_at": None,
            "reason": "Pesanan ini sudah dibatalkan.",
        }

    if order.status in ("Dikirim", "Selesai"):
        return {
            "can_cancel": False,
            "mode": "blocked",
            "window_expired": False,
            "deadline_at": None,
            "reason": (
                f"Pesanan berstatus {order.status} tidak dapat dibatalkan."
            ),
        }

    if latest_cancel is not None:
        if latest_cancel.status == "Menunggu Persetujuan":
            return {
                "can_cancel": False,
                "mode": "pending_admin",
                "window_expired": False,
                "deadline_at": None,
                "reason": "Permintaan pembatalan sedang menunggu persetujuan Admin.",
            }
        if latest_cancel.status == "Ditolak":
            return {
                "can_cancel": False,
                "mode": "rejected",
                "window_expired": False,
                "deadline_at": None,
                "reason": (
                    "Permintaan pembatalan untuk pesanan ini sudah pernah "
                    "ditolak oleh Admin dan tidak dapat diajukan ulang."
                ),
            }

    is_waiting_verification = (
        order.status == "Menunggu Verifikasi"
        or (
            order.status == "Menunggu Pembayaran"
            and payment is not None
            and payment.status == "Menunggu Approval"
        )
    )

    if is_waiting_verification or order.status == "Diproses":
        return {
            "can_cancel": True,
            "mode": "request",
            "window_expired": False,
            "deadline_at": None,
            "reason": None,
        }

    if order.status == "Menunggu Pembayaran":
        created_at = _normalize_dt(order.created_at)
        current_time = _normalize_dt(now) or datetime.now(timezone.utc).replace(tzinfo=None)
        if created_at is None:
            return {
                "can_cancel": False,
                "mode": "blocked",
                "window_expired": True,
                "deadline_at": None,
                "reason": "Waktu pembuatan pesanan tidak tersedia.",
            }

        deadline_at = created_at + AUTO_CANCEL_WINDOW
        if current_time <= deadline_at:
            return {
                "can_cancel": True,
                "mode": "auto",
                "window_expired": False,
                "deadline_at": deadline_at,
                "reason": None,
            }

        return {
            "can_cancel": False,
            "mode": "blocked",
            "window_expired": True,
            "deadline_at": deadline_at,
            "reason": (
                "Batas waktu pembatalan otomatis 15 menit sejak checkout telah berakhir."
            ),
        }

    return {
        "can_cancel": False,
        "mode": "blocked",
        "window_expired": False,
        "deadline_at": None,
        "reason": "Status pesanan saat ini tidak memungkinkan pembatalan.",
    }


def restore_order_stock_once(order, cancel_request):
    """Kembalikan stok produk untuk seluruh item pesanan tepat satu kali."""
    if cancel_request.stock_restored:
        return False

    existing_cancel_restored = (
        OrderCancellationRequest.query
        .filter_by(order_id=order.id, stock_restored=True)
        .first()
    )
    if existing_cancel_restored is not None:
        cancel_request.stock_restored = True
        return False

    gateway_restored = (
        Payment.query
        .filter_by(order_id=order.id, stock_restored_by_gateway=True)
        .first()
    )
    if gateway_restored is not None:
        cancel_request.stock_restored = True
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

    cancel_request.stock_restored = True
    return True


def reserve_order_stock_if_restored(order, payment, cancel_requests):
    """Pesan kembali stok secara deterministik jika sebelumnya sempat dikembalikan.

    Mengembalikan tuple ``(reserved_ok, was_previously_restored)``.
    Jika stok tidak mencukupi, stok dan seluruh flag restorasi tidak diubah.
    """
    was_restored = (
        any(bool(req.stock_restored) for req in cancel_requests)
        or bool(payment is not None and payment.stock_restored_by_gateway)
    )
    if not was_restored:
        return (True, False)

    product_quantities = {}
    for item in order.items:
        qty = item.quantity or 0
        if qty > 0:
            product_quantities[item.product_id] = (
                product_quantities.get(item.product_id, 0) + qty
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
            if product is None or (product.stock or 0) < qty:
                return (False, True)

        for product_id, qty in product_quantities.items():
            product_map[product_id].stock -= qty

    for req in cancel_requests:
        req.stock_restored = False
    if payment is not None:
        payment.stock_restored_by_gateway = False

    return (True, True)


def is_manual_payment_expired(
    order,
    payment=None,
    pending_cancel=None,
    pending_proof=None,
    now=None,
):
    """Periksa apakah pesanan transfer manual memenuhi seluruh syarat kedaluwarsa 24 jam."""
    if order is None or order.status != "Menunggu Pembayaran":
        return False

    if payment is None or payment.method not in MANUAL_PAYMENT_METHODS:
        return False

    if payment.status not in ("Menunggu Pembayaran", "Ditolak"):
        return False

    if pending_cancel is not None or pending_proof is not None:
        return False

    created_at = _normalize_dt(order.created_at)
    if created_at is None:
        return False

    current_time = _normalize_dt(now) or datetime.now(timezone.utc).replace(tzinfo=None)
    return current_time >= (created_at + MANUAL_PAYMENT_EXPIRY_WINDOW)


def apply_manual_order_expiry(order, payment):
    """Batalkan pesanan transfer manual kedaluwarsa dan kembalikan stok tepat satu kali.

    Caller wajib sudah mengunci ``Order`` dan ``Payment`` terlebih dahulu.
    """
    order.status = "Dibatalkan"
    payment.status = "Dibatalkan"

    cancel_request = OrderCancellationRequest(
        order_id=order.id,
        user_id=order.user_id,
        reason_category=MANUAL_EXPIRY_REASON_CATEGORY,
        reason_detail=MANUAL_EXPIRY_REASON_DETAIL,
        previous_order_status="Menunggu Pembayaran",
        status="Dibatalkan Otomatis",
        stock_restored=False,
    )
    db.session.add(cancel_request)
    restored = restore_order_stock_once(order, cancel_request)
    return cancel_request, restored


def expire_manual_order_by_id(order_id, now=None):
    """Kedaluwarsakan satu pesanan transfer manual secara atomik dan tahan konkurensi.

    Urutan penguncian: Order -> Payment -> PaymentProof -> OrderCancellationRequest -> Product.
    Mengembalikan ``'expired'``, ``'skipped'``, atau ``'failed'``.
    """
    try:
        order = (
            Order.query
            .filter_by(id=order_id)
            .with_for_update()
            .first()
        )
        if order is None:
            db.session.rollback()
            logging.info("MANUAL PAYMENT EXPIRY SKIPPED: order_id=%s, reason=not_found", order_id)
            return "skipped"

        payment = (
            Payment.query
            .filter_by(order_id=order.id, user_id=order.user_id)
            .with_for_update()
            .first()
        )
        if payment is None:
            db.session.rollback()
            logging.info("MANUAL PAYMENT EXPIRY SKIPPED: order_id=%s, reason=payment_not_found", order_id)
            return "skipped"

        pending_proof = (
            PaymentProof.query
            .filter_by(payment_id=payment.id, review_status="Menunggu")
            .with_for_update()
            .first()
        )
        pending_cancel = (
            OrderCancellationRequest.query
            .filter_by(order_id=order.id, status="Menunggu Persetujuan")
            .with_for_update()
            .first()
        )

        if not is_manual_payment_expired(
            order,
            payment=payment,
            pending_cancel=pending_cancel,
            pending_proof=pending_proof,
            now=now,
        ):
            db.session.rollback()
            logging.info(
                "MANUAL PAYMENT EXPIRY SKIPPED: order_id=%s, method=%s, order_status=%s, payment_status=%s, has_pending_cancel=%s, has_pending_proof=%s",
                order.id,
                payment.method,
                order.status,
                payment.status,
                pending_cancel is not None,
                pending_proof is not None,
            )
            return "skipped"

        _, stock_restored = apply_manual_order_expiry(order, payment)
        db.session.commit()
        logging.info(
            "MANUAL PAYMENT EXPIRED: order_id=%s, method=%s, reason=%s, stock_restored=%s",
            order.id,
            payment.method,
            MANUAL_EXPIRY_REASON_CATEGORY,
            stock_restored,
        )
        return "expired"

    except Exception:
        db.session.rollback()
        logging.exception("MANUAL PAYMENT EXPIRY FAILED: order_id=%s", order_id)
        return "failed"


def expire_stale_manual_orders(batch_size=50, now=None):
    """Proses seluruh pesanan transfer manual yang melewati 24 jam secara bertahap per batch."""
    limit = max(1, int(batch_size or 50))
    current_time = _normalize_dt(now) or datetime.now(timezone.utc).replace(tzinfo=None)
    cutoff = current_time - MANUAL_PAYMENT_EXPIRY_WINDOW

    checked = 0
    expired = 0
    skipped = 0
    failed = 0
    seen_ids = set()

    while True:
        query = (
            db.session.query(Order.id)
            .join(Payment, Payment.order_id == Order.id)
            .filter(
                Order.status == "Menunggu Pembayaran",
                Order.created_at <= cutoff,
                Payment.method.in_(MANUAL_PAYMENT_METHODS),
                Payment.status.in_(("Menunggu Pembayaran", "Ditolak")),
            )
        )
        if seen_ids:
            query = query.filter(~Order.id.in_(seen_ids))

        candidate_ids = [
            row[0]
            for row in query.order_by(Order.created_at.asc(), Order.id.asc())
            .limit(limit)
            .all()
        ]
        # Tutup transaksi baca batch sebelum mengunci per pesanan.
        db.session.rollback()

        if not candidate_ids:
            break

        for order_id in candidate_ids:
            seen_ids.add(order_id)
            checked += 1
            outcome = expire_manual_order_by_id(order_id, now=current_time)
            if outcome == "expired":
                expired += 1
            elif outcome == "skipped":
                skipped += 1
            else:
                failed += 1

    logging.info(
        "MANUAL PAYMENT EXPIRY SUMMARY: checked=%d, expired=%d, skipped=%d, failed=%d",
        checked,
        expired,
        skipped,
        failed,
    )
    return {
        "checked": checked,
        "expired": expired,
        "skipped": skipped,
        "failed": failed,
    }


def register_cli_commands(target_app):
    """Daftarkan perintah Flask CLI untuk pemeliharaan pesanan."""

    @target_app.cli.command("expire-manual-orders")
    @click.option(
        "--batch-size",
        default=50,
        show_default=True,
        type=click.IntRange(1, 500),
        help="Jumlah pesanan kandidat yang diproses per batch.",
    )
    def expire_manual_orders_command(batch_size):
        """Kedaluwarsakan pesanan transfer manual yang melewati batas 24 jam."""
        summary = expire_stale_manual_orders(batch_size=batch_size)
        click.echo(
            f"Checked={summary['checked']} Expired={summary['expired']} "
            f"Skipped={summary['skipped']} Failed={summary['failed']}"
        )
