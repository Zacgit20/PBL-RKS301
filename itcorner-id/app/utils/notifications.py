from app.models import Order, OrderCancellationRequest, Payment, PaymentProof


def build_order_notification(
    order,
    payment=None,
    latest_proof=None,
    latest_cancel=None,
):
    """Bangun satu notifikasi aktivitas pesanan sesuai status aktual Order/Payment."""
    if order is None:
        return None

    order_id = order.id
    timestamp = order.created_at.strftime("%d %b %Y, %H:%M") if order.created_at else "-"

    if order.status == "Dibatalkan":
        return {
            "order_id": order_id,
            "event_type": "order_cancelled",
            "category": "danger",
            "title": f"Pesanan {order_id} dibatalkan",
            "message": "Pesanan telah dibatalkan dan stok produk telah dikembalikan.",
            "timestamp": timestamp,
        }

    if latest_cancel is not None and latest_cancel.status == "Menunggu Persetujuan":
        return {
            "order_id": order_id,
            "event_type": "cancellation_pending",
            "category": "warning",
            "title": f"Permintaan pembatalan {order_id} menunggu persetujuan",
            "message": "Pengajuan pembatalan Anda sedang ditinjau oleh admin.",
            "timestamp": timestamp,
        }

    if order.status == "Selesai":
        return {
            "order_id": order_id,
            "event_type": "order_completed",
            "category": "success",
            "title": f"Pesanan {order_id} selesai",
            "message": "Pesanan telah selesai. Terima kasih telah berbelanja di ITCorner.id.",
            "timestamp": timestamp,
        }

    if order.status == "Dikirim":
        if order.courier_name:
            if order.tracking_number:
                message = (
                    f"Pesanan Anda telah dikirim melalui {order.courier_name} "
                    f"(Resi: {order.tracking_number}, simulasi pengiriman manual)."
                )
            else:
                message = (
                    f"Pesanan Anda telah dikirim melalui {order.courier_name} "
                    "(simulasi pengiriman manual)."
                )
        else:
            message = "Pesanan Anda telah dikirim ke alamat tujuan."

        return {
            "order_id": order_id,
            "event_type": "order_shipped",
            "category": "info",
            "title": f"Pesanan {order_id} sedang dikirim",
            "message": message,
            "timestamp": timestamp,
        }

    is_rejected = (
        payment is not None
        and (
            payment.status == "Ditolak"
            or (
                latest_proof is not None
                and latest_proof.review_status == "Ditolak"
                and payment.status != "Disetujui"
            )
        )
    )
    if is_rejected:
        reason = (
            latest_proof.rejection_reason
            if latest_proof is not None and latest_proof.rejection_reason
            else None
        )
        message = (
            f"Pembayaran ditolak (Alasan: {reason}). Silakan unggah ulang bukti transfer yang benar."
            if reason
            else "Pembayaran ditolak. Silakan unggah ulang bukti transfer yang benar."
        )
        return {
            "order_id": order_id,
            "event_type": "payment_rejected",
            "category": "danger",
            "title": f"Pembayaran pesanan {order_id} ditolak",
            "message": message,
            "timestamp": timestamp,
        }

    if payment is not None and payment.status == "Disetujui":
        return {
            "order_id": order_id,
            "event_type": "payment_approved",
            "category": "success",
            "title": f"Pembayaran pesanan {order_id} disetujui",
            "message": "Pembayaran telah disetujui oleh admin. Pesanan Anda sedang diproses.",
            "timestamp": timestamp,
        }

    if payment is not None and payment.status == "Menunggu Approval":
        return {
            "order_id": order_id,
            "event_type": "payment_pending_review",
            "category": "warning",
            "title": f"Bukti pembayaran {order_id} sedang ditinjau",
            "message": "Bukti transfer sudah diterima dan sedang menunggu pemeriksaan admin.",
            "timestamp": timestamp,
        }

    if order.status == "Menunggu Pembayaran":
        return {
            "order_id": order_id,
            "event_type": "checkout_success",
            "category": "info",
            "title": f"Checkout berhasil untuk pesanan {order_id}",
            "message": "Pesanan berhasil dibuat. Silakan unggah bukti pembayaran agar pesanan dapat diproses.",
            "timestamp": timestamp,
        }

    return None


def get_customer_order_notifications(user_id, limit=5):
    """Ambil daftar notifikasi pesanan milik customer tertentu tanpa duplikasi."""
    if not user_id:
        return []

    user_orders = (
        Order.query
        .filter(Order.user_id == user_id)
        .order_by(Order.created_at.desc())
        .limit(limit)
        .all()
    )
    if not user_orders:
        return []

    order_ids = [order.id for order in user_orders]
    user_payments = Payment.query.filter(
        Payment.user_id == user_id,
        Payment.order_id.in_(order_ids),
    ).all()
    payment_map = {payment.order_id: payment for payment in user_payments}

    payment_ids = [payment.id for payment in user_payments]
    proof_map = {}
    if payment_ids:
        proofs = (
            PaymentProof.query
            .filter(PaymentProof.payment_id.in_(payment_ids))
            .order_by(PaymentProof.uploaded_at.desc(), PaymentProof.id.desc())
            .all()
        )
        for proof in proofs:
            if proof.payment_id not in proof_map:
                proof_map[proof.payment_id] = proof

    cancel_map = {}
    cancels = (
        OrderCancellationRequest.query
        .filter(
            OrderCancellationRequest.user_id == user_id,
            OrderCancellationRequest.order_id.in_(order_ids),
        )
        .order_by(
            OrderCancellationRequest.created_at.desc(),
            OrderCancellationRequest.id.desc(),
        )
        .all()
    )
    for cancel_req in cancels:
        if cancel_req.order_id not in cancel_map:
            cancel_map[cancel_req.order_id] = cancel_req

    notifications = []
    seen_order_ids = set()
    for order in user_orders:
        if order.id in seen_order_ids:
            continue
        seen_order_ids.add(order.id)

        payment = payment_map.get(order.id)
        latest_proof = proof_map.get(payment.id) if payment else None
        latest_cancel = cancel_map.get(order.id)
        notif = build_order_notification(
            order,
            payment=payment,
            latest_proof=latest_proof,
            latest_cancel=latest_cancel,
        )
        if notif is not None:
            notifications.append(notif)

    return notifications
