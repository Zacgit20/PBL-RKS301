import re

COURIER_CHOICES = (
    "JNE",
    "J&T Express",
    "SiCepat",
    "POS Indonesia",
    "Kurir Toko",
)

STORE_COURIER_NAME = "Kurir Toko"
SHIPPING_EDITABLE_STATUSES = ("Diproses", "Dikirim")
MAX_TRACKING_NUMBER_LENGTH = 100
MAX_SHIPPING_NOTE_LENGTH = 500
_TRACKING_NUMBER_RE = re.compile(r"^[A-Za-z0-9\-_/. ]+$")


def validate_shipping_input(courier_name, tracking_number="", shipping_note=""):
    """Validasi input simulasi pengiriman kurir manual di sisi server."""
    courier = (courier_name or "").strip()
    tracking = (tracking_number or "").strip()
    note = (shipping_note or "").strip()

    if not courier:
        return None, "Nama kurir wajib dipilih."

    if courier not in COURIER_CHOICES:
        return None, "Pilihan kurir tidak valid."

    if courier != STORE_COURIER_NAME and not tracking:
        return None, "Nomor resi wajib diisi untuk ekspedisi selain Kurir Toko."

    if tracking:
        if len(tracking) > MAX_TRACKING_NUMBER_LENGTH:
            return None, (
                f"Nomor resi maksimal {MAX_TRACKING_NUMBER_LENGTH} karakter."
            )
        if not _TRACKING_NUMBER_RE.match(tracking):
            return None, (
                "Nomor resi hanya boleh berisi huruf, angka, spasi, "
                "serta karakter '-', '_', '/', atau '.'."
            )

    if note and len(note) > MAX_SHIPPING_NOTE_LENGTH:
        return None, (
            f"Catatan pengiriman maksimal {MAX_SHIPPING_NOTE_LENGTH} karakter."
        )

    return {
        "courier_name": courier,
        "tracking_number": tracking or None,
        "shipping_note": note or None,
    }, None


def format_shipping_timestamp(dt):
    """Format timestamp pengiriman menjadi teks tanggal yang konsisten."""
    return dt.strftime("%d %b %Y, %H:%M") if dt else None


def _format_courier_detail(courier_name, tracking_number):
    if not courier_name:
        return "Informasi kurir belum dilengkapi."
    if tracking_number:
        return f"Kurir: {courier_name} • Resi: {tracking_number}"
    if courier_name == STORE_COURIER_NAME:
        return f"Kurir: {courier_name} • (Tanpa nomor resi)"
    return f"Kurir: {courier_name}"


def build_shipping_history(order, payment=None, latest_cancel=None):
    """Bangun riwayat milestone pengiriman kronologis tanpa tabel audit tambahan."""
    if order is None:
        return []

    history = [
        {
            "title": "Pesanan Dibuat",
            "detail": f"Pesanan {order.id} telah tercatat di sistem.",
            "timestamp": format_shipping_timestamp(order.created_at),
            "state": "completed",
        }
    ]

    if order.status == "Dibatalkan":
        cancel_ts = None
        if latest_cancel is not None:
            cancel_ts = latest_cancel.reviewed_at or latest_cancel.created_at
        history.append(
            {
                "title": "Pesanan Dibatalkan",
                "detail": "Pesanan telah dibatalkan dan tidak dilanjutkan ke pengiriman.",
                "timestamp": format_shipping_timestamp(cancel_ts),
                "state": "cancelled",
            }
        )
        return history

    if (payment is not None and payment.status == "Disetujui") or order.status in (
        "Diproses",
        "Dikirim",
        "Selesai",
    ):
        history.append(
            {
                "title": "Pembayaran Disetujui & Pesanan Diproses",
                "detail": "Pesanan sedang disiapkan untuk pengiriman.",
                "timestamp": format_shipping_timestamp(
                    payment.payment_date if payment is not None else None
                ),
                "state": "completed",
            }
        )

    if order.status == "Diproses" and order.courier_name:
        history.append(
            {
                "title": "Informasi Pengiriman Disiapkan (Simulasi)",
                "detail": _format_courier_detail(
                    order.courier_name,
                    order.tracking_number,
                ),
                "timestamp": format_shipping_timestamp(order.shipping_updated_at),
                "state": "current",
            }
        )

    if order.status in ("Dikirim", "Selesai"):
        history.append(
            {
                "title": "Pesanan Dikirim (Simulasi)",
                "detail": _format_courier_detail(
                    order.courier_name,
                    order.tracking_number,
                ),
                "timestamp": format_shipping_timestamp(
                    order.shipped_at or order.shipping_updated_at
                ),
                "state": "completed" if order.status == "Selesai" else "current",
            }
        )

    if order.status == "Selesai":
        history.append(
            {
                "title": "Pesanan Selesai",
                "detail": "Pesanan telah diterima dan diselesaikan oleh Admin.",
                "timestamp": format_shipping_timestamp(
                    order.delivered_at or order.shipping_updated_at
                ),
                "state": "completed",
            }
        )

    return history


def build_shipping_summary(order, payment=None, latest_cancel=None):
    """Bangun ringkasan informasi pengiriman untuk Admin dan Customer."""
    if order is None:
        return {
            "has_shipping_info": False,
            "is_simulation": True,
            "courier_name": None,
            "tracking_number": None,
            "shipping_note": None,
            "shipping_updated_at": None,
            "shipped_at": None,
            "delivered_at": None,
            "history": [],
        }

    has_shipping_info = bool(
        order.courier_name or order.tracking_number or order.shipping_note
    )
    return {
        "has_shipping_info": has_shipping_info,
        "is_simulation": True,
        "courier_name": order.courier_name,
        "tracking_number": order.tracking_number,
        "shipping_note": order.shipping_note,
        "shipping_updated_at": format_shipping_timestamp(order.shipping_updated_at),
        "shipped_at": format_shipping_timestamp(order.shipped_at),
        "delivered_at": format_shipping_timestamp(order.delivered_at),
        "history": build_shipping_history(
            order,
            payment=payment,
            latest_cancel=latest_cancel,
        ),
    }
