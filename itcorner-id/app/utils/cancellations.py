from datetime import datetime, timedelta, timezone

from app.models import OrderCancellationRequest, Payment, Product

CANCELLATION_REASON_CATEGORIES = (
    "Berubah pikiran",
    "Salah memilih produk",
    "Ingin mengganti pesanan",
    "Lainnya",
)

AUTO_CANCEL_WINDOW = timedelta(minutes=15)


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
