import os
import sys
from datetime import datetime, timedelta, timezone
from decimal import Decimal

sys.path.insert(
    0,
    os.path.abspath(os.path.join(os.path.dirname(__file__), "../..")),
)

import pytest
from flask import Flask
from flask_wtf.csrf import CSRFProtect
from werkzeug.security import generate_password_hash

os.environ.setdefault("FLASK_SECRET_KEY", "unit-test-secret-key-not-for-prod")
os.environ.setdefault("DB_PASSWORD", "unit-test-db-pass")
os.environ.setdefault("REDIS_PASSWORD", "unit-test-redis-pass")

from app.extensions import db, mail, limiter
from app.models import (
    Order,
    OrderCancellationRequest,
    OrderItem,
    Payment,
    PaymentProof,
    Product,
    User,
)
from app.routes import register_blueprints


@pytest.fixture
def cancel_app():
    test_app = Flask(
        __name__,
        template_folder=os.path.abspath(
            os.path.join(os.path.dirname(__file__), "../../app/templates")
        ),
        static_folder=os.path.abspath(
            os.path.join(os.path.dirname(__file__), "../../app/static")
        ),
    )
    test_app.config.update(
        TESTING=True,
        SECRET_KEY="unit-test-secret-key",
        SQLALCHEMY_DATABASE_URI="sqlite:///:memory:",
        SQLALCHEMY_TRACK_MODIFICATIONS=False,
        WTF_CSRF_ENABLED=False,
        RATELIMIT_STORAGE_URI="memory://",
    )

    db.init_app(test_app)
    CSRFProtect(test_app)
    mail.init_app(test_app)

    prev_enabled = limiter.enabled
    limiter.enabled = False
    register_blueprints(test_app)

    with test_app.app_context():
        db.create_all()
        cust_a = User(
            name="Customer A",
            email="cust.a@example.com",
            phone="081234567890",
            password_hash=generate_password_hash("Password123!"),
            role="Pelanggan",
            status="Aktif",
        )
        cust_b = User(
            name="Customer B",
            email="cust.b@example.com",
            phone="081234567891",
            password_hash=generate_password_hash("Password123!"),
            role="Pelanggan",
            status="Aktif",
        )
        admin_user = User(
            name="Admin Toko",
            email="admin@example.com",
            phone="081234567899",
            password_hash=generate_password_hash("AdminPass123!"),
            role="Admin",
            status="Aktif",
        )
        product = Product(
            sku="ITC-CANCEL-1",
            name="Router Uji",
            category="Aksesori",
            price_num=Decimal("1000000.00"),
            stock=10,
            specs="Gigabit",
            image="uploads/products/test.jpg",
            is_active=True,
        )
        db.session.add_all([cust_a, cust_b, admin_user, product])
        db.session.commit()

    yield test_app

    with test_app.app_context():
        db.session.remove()
        db.drop_all()
    limiter.enabled = prev_enabled


def _seed_order(
    app,
    user_id,
    order_id,
    order_status="Menunggu Pembayaran",
    payment_status="Menunggu Pembayaran",
    minutes_ago=5,
    quantity=2,
):
    with app.app_context():
        product = Product.query.first()
        created_at = (
            datetime.now(timezone.utc).replace(tzinfo=None)
            - timedelta(minutes=minutes_ago)
        )
        order = Order(
            id=order_id,
            user_id=user_id,
            total_amount=Decimal("2035000.00"),
            shipping_fee=Decimal("35000.00"),
            status=order_status,
            recipient_name="Penerima Uji",
            recipient_phone="081234567890",
            shipping_address="Jl. Uji No. 1",
            province="Kepulauan Riau",
            city="Batam",
            district="Batam Kota",
            postal_code="29444",
            created_at=created_at,
        )
        db.session.add(order)
        db.session.flush()

        db.session.add(
            OrderItem(
                order_id=order.id,
                product_id=product.id,
                quantity=quantity,
                price_at_purchase=Decimal("1000000.00"),
            )
        )
        db.session.add(
            Payment(
                id=f"PAY-{order_id}",
                user_id=user_id,
                order_id=order.id,
                amount_num=Decimal("2035000.00"),
                method="Transfer BCA",
                status=payment_status,
            )
        )
        db.session.commit()


def _login_session(client, user_id, role="Pelanggan"):
    with client.session_transaction() as sess:
        sess["user_id"] = user_id
        sess["role"] = role


def _get_user_id(app, email):
    with app.app_context():
        return User.query.filter_by(email=email).first().id


@pytest.mark.parametrize(
    "reason_category,reason_detail",
    [
        ("Berubah pikiran", ""),
        ("Salah memilih produk", ""),
        ("Ingin mengganti pesanan", "Mau ganti tipe lain"),
        ("Lainnya", "Alamat pengiriman salah"),
    ],
)
def test_auto_cancel_within_15_minutes_all_reason_categories(
    cancel_app,
    reason_category,
    reason_detail,
):
    cust_a_id = _get_user_id(cancel_app, "cust.a@example.com")
    order_id = f"ORD-AUTO-{reason_category[:4].upper()}"
    _seed_order(
        cancel_app,
        user_id=cust_a_id,
        order_id=order_id,
        order_status="Menunggu Pembayaran",
        payment_status="Menunggu Pembayaran",
        minutes_ago=5,
        quantity=2,
    )

    client = cancel_app.test_client()
    _login_session(client, cust_a_id)

    resp = client.post(
        f"/orders/{order_id}/cancel",
        data={
            "reason_category": reason_category,
            "reason_detail": reason_detail,
        },
        follow_redirects=True,
    )
    assert resp.status_code == 200
    body = resp.get_data(as_text=True)
    assert "Dibatalkan" in body

    with cancel_app.app_context():
        order = db.session.get(Order, order_id)
        payment = Payment.query.filter_by(order_id=order_id).first()
        product = Product.query.first()
        cancel_req = OrderCancellationRequest.query.filter_by(order_id=order_id).first()

        assert order.status == "Dibatalkan"
        assert payment.status == "Dibatalkan"
        assert cancel_req.status == "Dibatalkan Otomatis"
        assert cancel_req.stock_restored is True
        assert product.stock == 12  # 10 + 2 dikembalikan

    # Pembatalan ulang tidak boleh mengembalikan stok kedua kali
    second_resp = client.post(
        f"/orders/{order_id}/cancel",
        data={"reason_category": "Berubah pikiran", "reason_detail": ""},
        follow_redirects=True,
    )
    assert second_resp.status_code == 200
    with cancel_app.app_context():
        assert Product.query.first().stock == 12


def test_auto_cancel_rejected_after_15_minutes(cancel_app):
    cust_a_id = _get_user_id(cancel_app, "cust.a@example.com")
    _seed_order(
        cancel_app,
        user_id=cust_a_id,
        order_id="ORD-EXPIRED-15",
        order_status="Menunggu Pembayaran",
        payment_status="Menunggu Pembayaran",
        minutes_ago=20,
        quantity=2,
    )

    client = cancel_app.test_client()
    _login_session(client, cust_a_id)

    resp = client.post(
        "/orders/ORD-EXPIRED-15/cancel",
        data={"reason_category": "Berubah pikiran", "reason_detail": ""},
        follow_redirects=True,
    )
    assert resp.status_code == 200
    body = resp.get_data(as_text=True)
    assert "15 menit" in body

    with cancel_app.app_context():
        order = db.session.get(Order, "ORD-EXPIRED-15")
        assert order.status == "Menunggu Pembayaran"
        assert Product.query.first().stock == 10
        assert OrderCancellationRequest.query.filter_by(order_id="ORD-EXPIRED-15").count() == 0


def test_lainnya_without_detail_is_rejected(cancel_app):
    cust_a_id = _get_user_id(cancel_app, "cust.a@example.com")
    _seed_order(
        cancel_app,
        user_id=cust_a_id,
        order_id="ORD-LAINNYA-EMPTY",
        minutes_ago=3,
    )

    client = cancel_app.test_client()
    _login_session(client, cust_a_id)

    resp = client.post(
        "/orders/ORD-LAINNYA-EMPTY/cancel",
        data={"reason_category": "Lainnya", "reason_detail": "   "},
        follow_redirects=True,
    )
    assert resp.status_code == 200
    assert "Penjelasan wajib diisi" in resp.get_data(as_text=True)

    with cancel_app.app_context():
        order = db.session.get(Order, "ORD-LAINNYA-EMPTY")
        assert order.status == "Menunggu Pembayaran"
        assert Product.query.first().stock == 10


@pytest.mark.parametrize(
    "order_status,payment_status,order_id",
    [
        ("Menunggu Pembayaran", "Menunggu Approval", "ORD-WAIT-VERIFY"),
        ("Diproses", "Disetujui", "ORD-IN-PROCESS"),
    ],
)
def test_request_cancellation_and_admin_approve_restores_stock_once(
    cancel_app,
    order_status,
    payment_status,
    order_id,
):
    cust_a_id = _get_user_id(cancel_app, "cust.a@example.com")
    admin_id = _get_user_id(cancel_app, "admin@example.com")
    _seed_order(
        cancel_app,
        user_id=cust_a_id,
        order_id=order_id,
        order_status=order_status,
        payment_status=payment_status,
        minutes_ago=30,
        quantity=3,
    )

    cust_client = cancel_app.test_client()
    _login_session(cust_client, cust_a_id, "Pelanggan")

    req_resp = cust_client.post(
        f"/orders/{order_id}/cancel",
        data={"reason_category": "Salah memilih produk", "reason_detail": "Salah SKU"},
        follow_redirects=True,
    )
    assert req_resp.status_code == 200
    assert "Menunggu Persetujuan" in req_resp.get_data(as_text=True)

    # Status order & stok belum berubah sebelum disetujui Admin
    with cancel_app.app_context():
        order = db.session.get(Order, order_id)
        cancel_req = OrderCancellationRequest.query.filter_by(order_id=order_id).first()
        assert order.status == order_status
        assert cancel_req.status == "Menunggu Persetujuan"
        assert cancel_req.stock_restored is False
        assert Product.query.first().stock == 10
        cancel_req_id = cancel_req.id

    admin_client = cancel_app.test_client()
    _login_session(admin_client, admin_id, "Admin")

    approve_resp = admin_client.post(
        "/admin/cancellations/action",
        data={
            "cancellation_id": str(cancel_req_id),
            "action": "approve",
            "reason": "Disetujui sesuai permintaan",
        },
        follow_redirects=True,
    )
    assert approve_resp.status_code == 200

    with cancel_app.app_context():
        order = db.session.get(Order, order_id)
        cancel_req = db.session.get(OrderCancellationRequest, cancel_req_id)
        assert order.status == "Dibatalkan"
        assert cancel_req.status == "Disetujui"
        assert cancel_req.stock_restored is True
        assert Product.query.first().stock == 13

    # Approve ulang harus ditolak & stok tidak boleh bertambah lagi
    dup_resp = admin_client.post(
        "/admin/cancellations/action",
        data={
            "cancellation_id": str(cancel_req_id),
            "action": "approve",
            "reason": "Duplikat",
        },
        follow_redirects=True,
    )
    assert dup_resp.status_code == 200
    with cancel_app.app_context():
        assert Product.query.first().stock == 13

    # Riwayat & Detail Pesanan menampilkan Dibatalkan
    orders_body = cust_client.get("/orders").get_data(as_text=True)
    detail_body = cust_client.get(f"/orders/{order_id}").get_data(as_text=True)
    assert "Dibatalkan" in orders_body
    assert "Dibatalkan" in detail_body
    assert "Disetujui sesuai permintaan" in detail_body


def test_admin_reject_requires_reason_and_keeps_order_running(cancel_app):
    cust_a_id = _get_user_id(cancel_app, "cust.a@example.com")
    admin_id = _get_user_id(cancel_app, "admin@example.com")
    _seed_order(
        cancel_app,
        user_id=cust_a_id,
        order_id="ORD-REJECT-1",
        order_status="Diproses",
        payment_status="Disetujui",
        minutes_ago=40,
        quantity=2,
    )

    cust_client = cancel_app.test_client()
    _login_session(cust_client, cust_a_id, "Pelanggan")
    cust_client.post(
        "/orders/ORD-REJECT-1/cancel",
        data={"reason_category": "Berubah pikiran", "reason_detail": ""},
    )

    with cancel_app.app_context():
        cancel_req_id = (
            OrderCancellationRequest.query
            .filter_by(order_id="ORD-REJECT-1")
            .first()
            .id
        )

    admin_client = cancel_app.test_client()
    _login_session(admin_client, admin_id, "Admin")

    # Tolak tanpa alasan ditolak
    no_reason_resp = admin_client.post(
        "/admin/cancellations/action",
        data={"cancellation_id": str(cancel_req_id), "action": "reject", "reason": "  "},
        follow_redirects=True,
    )
    assert "Alasan penolakan pembatalan wajib diisi." in no_reason_resp.get_data(as_text=True)

    # Tolak dengan alasan valid
    reject_resp = admin_client.post(
        "/admin/cancellations/action",
        data={
            "cancellation_id": str(cancel_req_id),
            "action": "reject",
            "reason": "Paket sudah siap dikirim oleh gudang",
        },
        follow_redirects=True,
    )
    assert reject_resp.status_code == 200

    with cancel_app.app_context():
        order = db.session.get(Order, "ORD-REJECT-1")
        cancel_req = db.session.get(OrderCancellationRequest, cancel_req_id)
        assert order.status == "Diproses"
        assert cancel_req.status == "Ditolak"
        assert cancel_req.stock_restored is False
        assert Product.query.first().stock == 10

    detail_body = cust_client.get("/orders/ORD-REJECT-1").get_data(as_text=True)
    assert "Paket sudah siap dikirim oleh gudang" in detail_body
    assert "Pesanan tetap berjalan dengan status Diproses" in detail_body


@pytest.mark.parametrize("order_status", ["Dikirim", "Selesai"])
def test_shipped_or_completed_orders_cannot_be_cancelled(cancel_app, order_status):
    cust_a_id = _get_user_id(cancel_app, "cust.a@example.com")
    order_id = f"ORD-{order_status.upper()}"
    _seed_order(
        cancel_app,
        user_id=cust_a_id,
        order_id=order_id,
        order_status=order_status,
        payment_status="Disetujui",
        minutes_ago=60,
    )

    client = cancel_app.test_client()
    _login_session(client, cust_a_id, "Pelanggan")

    resp = client.post(
        f"/orders/{order_id}/cancel",
        data={"reason_category": "Berubah pikiran", "reason_detail": ""},
        follow_redirects=True,
    )
    assert resp.status_code == 200
    assert f"Pesanan berstatus {order_status} tidak dapat dibatalkan." in resp.get_data(as_text=True)

    with cancel_app.app_context():
        assert db.session.get(Order, order_id).status == order_status


def test_idor_and_privilege_escalation_blocked_and_legacy_orders_readable(cancel_app):
    cust_a_id = _get_user_id(cancel_app, "cust.a@example.com")
    cust_b_id = _get_user_id(cancel_app, "cust.b@example.com")
    _seed_order(
        cancel_app,
        user_id=cust_a_id,
        order_id="ORD-LEGACY-A",
        order_status="Diproses",
        payment_status="Disetujui",
        minutes_ago=120,
    )
    _seed_order(
        cancel_app,
        user_id=cust_b_id,
        order_id="ORD-OTHER-B",
        order_status="Menunggu Pembayaran",
        payment_status="Menunggu Pembayaran",
        minutes_ago=2,
    )

    client_a = cancel_app.test_client()
    _login_session(client_a, cust_a_id, "Pelanggan")

    # Customer A tidak bisa membatalkan order milik Customer B
    idor_resp = client_a.post(
        "/orders/ORD-OTHER-B/cancel",
        data={"reason_category": "Berubah pikiran", "reason_detail": ""},
    )
    assert idor_resp.status_code == 404

    # Customer tidak bisa mengakses fungsi Admin pembatalan
    assert client_a.get("/admin/cancellations").status_code == 404
    assert client_a.post(
        "/admin/cancellations/action",
        data={"cancellation_id": "1", "action": "approve"},
    ).status_code == 404

    # Pesanan lama tanpa cancellation request tetap dapat dibuka di /orders & /orders/<id>
    assert client_a.get("/orders").status_code == 200
    assert client_a.get("/orders/ORD-LEGACY-A").status_code == 200


def test_customer_cannot_resubmit_cancellation_after_admin_rejection(cancel_app):
    cust_a_id = _get_user_id(cancel_app, "cust.a@example.com")
    admin_id = _get_user_id(cancel_app, "admin@example.com")
    _seed_order(
        cancel_app,
        user_id=cust_a_id,
        order_id="ORD-NORESUBMIT-1",
        order_status="Diproses",
        payment_status="Disetujui",
        minutes_ago=30,
    )

    cust_client = cancel_app.test_client()
    _login_session(cust_client, cust_a_id, "Pelanggan")
    cust_client.post(
        "/orders/ORD-NORESUBMIT-1/cancel",
        data={"reason_category": "Berubah pikiran", "reason_detail": ""},
    )

    with cancel_app.app_context():
        cancel_req_id = (
            OrderCancellationRequest.query
            .filter_by(order_id="ORD-NORESUBMIT-1")
            .first()
            .id
        )

    admin_client = cancel_app.test_client()
    _login_session(admin_client, admin_id, "Admin")
    admin_client.post(
        "/admin/cancellations/action",
        data={
            "cancellation_id": str(cancel_req_id),
            "action": "reject",
            "reason": "Pesanan sudah dipacking",
        },
    )

    resubmit_resp = cust_client.post(
        "/orders/ORD-NORESUBMIT-1/cancel",
        data={"reason_category": "Salah memilih produk", "reason_detail": ""},
        follow_redirects=True,
    )
    assert resubmit_resp.status_code == 200
    assert "tidak dapat diajukan ulang" in resubmit_resp.get_data(as_text=True)

    with cancel_app.app_context():
        assert (
            OrderCancellationRequest.query
            .filter_by(order_id="ORD-NORESUBMIT-1")
            .count()
            == 1
        )


def test_partial_unique_index_prevents_duplicate_pending_cancellation(cancel_app):
    from sqlalchemy.exc import IntegrityError

    cust_a_id = _get_user_id(cancel_app, "cust.a@example.com")
    _seed_order(
        cancel_app,
        user_id=cust_a_id,
        order_id="ORD-PARTIAL-UNIQ",
        order_status="Diproses",
        payment_status="Disetujui",
        minutes_ago=25,
    )

    with cancel_app.app_context():
        first = OrderCancellationRequest(
            order_id="ORD-PARTIAL-UNIQ",
            user_id=cust_a_id,
            reason_category="Berubah pikiran",
            previous_order_status="Diproses",
            status="Menunggu Persetujuan",
            stock_restored=False,
        )
        db.session.add(first)
        db.session.commit()

        second = OrderCancellationRequest(
            order_id="ORD-PARTIAL-UNIQ",
            user_id=cust_a_id,
            reason_category="Salah memilih produk",
            previous_order_status="Diproses",
            status="Menunggu Persetujuan",
            stock_restored=False,
        )
        db.session.add(second)
        with pytest.raises(IntegrityError):
            db.session.commit()
        db.session.rollback()


def test_admin_cannot_approve_payment_when_cancellation_is_pending(cancel_app):
    from app.models import PaymentProof

    cust_a_id = _get_user_id(cancel_app, "cust.a@example.com")
    admin_id = _get_user_id(cancel_app, "admin@example.com")
    _seed_order(
        cancel_app,
        user_id=cust_a_id,
        order_id="ORD-PAY-BLOCK",
        order_status="Menunggu Pembayaran",
        payment_status="Menunggu Approval",
        minutes_ago=20,
    )

    with cancel_app.app_context():
        db.session.add(
            PaymentProof(
                payment_id="PAY-ORD-PAY-BLOCK",
                filename="proof_block.jpg",
                review_status="Menunggu",
            )
        )
        db.session.add(
            OrderCancellationRequest(
                order_id="ORD-PAY-BLOCK",
                user_id=cust_a_id,
                reason_category="Berubah pikiran",
                previous_order_status="Menunggu Pembayaran",
                status="Menunggu Persetujuan",
                stock_restored=False,
            )
        )
        db.session.commit()

    admin_client = cancel_app.test_client()
    _login_session(admin_client, admin_id, "Admin")

    resp = admin_client.post(
        "/admin/payments/action",
        data={"payment_id": "PAY-ORD-PAY-BLOCK", "action": "approve"},
        follow_redirects=True,
    )
    assert resp.status_code == 200
    assert "permintaan pembatalan yang menunggu persetujuan" in resp.get_data(as_text=True)

    with cancel_app.app_context():
        assert db.session.get(Order, "ORD-PAY-BLOCK").status == "Menunggu Pembayaran"
        assert Payment.query.filter_by(order_id="ORD-PAY-BLOCK").first().status == "Menunggu Approval"


def test_upload_payment_proof_blocked_when_order_not_waiting_payment(cancel_app):
    from io import BytesIO

    cust_a_id = _get_user_id(cancel_app, "cust.a@example.com")
    _seed_order(
        cancel_app,
        user_id=cust_a_id,
        order_id="ORD-CANCELLED-UPLOAD",
        order_status="Dibatalkan",
        payment_status="Menunggu Pembayaran",
        minutes_ago=5,
    )

    cust_client = cancel_app.test_client()
    _login_session(cust_client, cust_a_id, "Pelanggan")

    resp = cust_client.post(
        "/orders/ORD-CANCELLED-UPLOAD/payment-proof",
        data={"payment_proof": (BytesIO(b"fake"), "proof.png")},
        content_type="multipart/form-data",
        follow_redirects=True,
    )
    assert resp.status_code == 200
    assert "hanya dapat diunggah untuk pesanan berstatus Menunggu Pembayaran" in resp.get_data(as_text=True)


def test_approved_cancellation_reverts_payment_and_excludes_from_revenue_and_reviews(cancel_app):
    from app.models import ProductReview

    cust_a_id = _get_user_id(cancel_app, "cust.a@example.com")
    admin_id = _get_user_id(cancel_app, "admin@example.com")

    _seed_order(
        cancel_app,
        user_id=cust_a_id,
        order_id="ORD-REV-EXCL",
        order_status="Diproses",
        payment_status="Disetujui",
        minutes_ago=10,
        quantity=2,
    )
    _seed_order(
        cancel_app,
        user_id=cust_a_id,
        order_id="ORD-LEGACY-CANC",
        order_status="Dibatalkan",
        payment_status="Disetujui",
        minutes_ago=20,
        quantity=1,
    )

    now_naive = datetime.now(timezone.utc).replace(tzinfo=None)
    with cancel_app.app_context():
        p1 = Payment.query.filter_by(order_id="ORD-REV-EXCL").first()
        p2 = Payment.query.filter_by(order_id="ORD-LEGACY-CANC").first()
        p1.approved_at = now_naive
        p2.approved_at = now_naive
        p1.payment_date = now_naive
        p2.payment_date = now_naive
        product = Product.query.first()
        product_id = product.id
        order_item = OrderItem.query.filter_by(order_id="ORD-REV-EXCL").first()
        order_item_id = order_item.id
        cancel_req = OrderCancellationRequest(
            order_id="ORD-REV-EXCL",
            user_id=cust_a_id,
            reason_category="Berubah pikiran",
            previous_order_status="Diproses",
            status="Menunggu Persetujuan",
        )
        db.session.add(cancel_req)
        db.session.commit()
        req_id = cancel_req.id

    admin_client = cancel_app.test_client()
    _login_session(admin_client, admin_id, "Admin")

    # Sebelum approval: hanya ORD-REV-EXCL dihitung, ORD-LEGACY-CANC sudah tersaring
    dash_before = admin_client.get("/admin/dashboard")
    assert dash_before.status_code == 200
    assert "2.035.000" in dash_before.get_data(as_text=True)

    rep_before = admin_client.get("/admin/reports")
    assert rep_before.status_code == 200
    rep_before_html = rep_before.get_data(as_text=True)
    assert "ORD-REV-EXCL" in rep_before_html
    assert "ORD-LEGACY-CANC" not in rep_before_html

    # Approve pembatalan -> Payment harus ikut menjadi Dibatalkan
    approve_resp = admin_client.post(
        "/admin/cancellations/action",
        data={
            "cancellation_id": str(req_id),
            "action": "approve",
            "reason": "Disetujui untuk audit",
        },
        follow_redirects=False,
    )
    assert approve_resp.status_code == 302

    with cancel_app.app_context():
        order = db.session.get(Order, "ORD-REV-EXCL")
        payment = Payment.query.filter_by(order_id="ORD-REV-EXCL").first()
        assert order.status == "Dibatalkan"
        assert payment.status == "Dibatalkan"

    dash_after = admin_client.get("/admin/dashboard")
    assert dash_after.status_code == 200
    assert "2.035.000" not in dash_after.get_data(as_text=True)

    rep_after = admin_client.get("/admin/reports")
    assert rep_after.status_code == 200
    assert "ORD-REV-EXCL" not in rep_after.get_data(as_text=True)

    pdf_resp = admin_client.get("/admin/reports/export/pdf")
    assert pdf_resp.status_code == 200
    assert pdf_resp.data.startswith(b"%PDF")

    xlsx_resp = admin_client.get("/admin/reports/export/excel")
    assert xlsx_resp.status_code == 200

    # Pelanggan dengan pesanan dibatalkan tidak boleh dapat menulis ulasan
    cust_client = cancel_app.test_client()
    _login_session(cust_client, cust_a_id, "Pelanggan")
    detail_resp = cust_client.get(f"/detail/{product_id}")
    assert detail_resp.status_code == 200
    assert "ORD-REV-EXCL" not in detail_resp.get_data(as_text=True)

    review_resp = cust_client.post(
        f"/detail/{product_id}/review/{order_item_id}",
        data={"rating": "5", "comment": "Tidak boleh lolos"},
        follow_redirects=False,
    )
    assert review_resp.status_code == 302
    with cancel_app.app_context():
        assert ProductReview.query.count() == 0


def test_upload_payment_proof_blocked_when_cancellation_pending_or_payment_cancelled(cancel_app):
    from io import BytesIO

    cust_a_id = _get_user_id(cancel_app, "cust.a@example.com")
    _seed_order(
        cancel_app,
        user_id=cust_a_id,
        order_id="ORD-PEND-CANCEL",
        order_status="Menunggu Pembayaran",
        payment_status="Menunggu Pembayaran",
        minutes_ago=25,
    )
    _seed_order(
        cancel_app,
        user_id=cust_a_id,
        order_id="ORD-PAY-CANC",
        order_status="Menunggu Pembayaran",
        payment_status="Dibatalkan",
        minutes_ago=25,
    )
    with cancel_app.app_context():
        db.session.add(
            OrderCancellationRequest(
                order_id="ORD-PEND-CANCEL",
                user_id=cust_a_id,
                reason_category="Berubah pikiran",
                previous_order_status="Menunggu Pembayaran",
                status="Menunggu Persetujuan",
            )
        )
        db.session.commit()

    cust_client = cancel_app.test_client()
    _login_session(cust_client, cust_a_id, "Pelanggan")

    resp_pending = cust_client.post(
        "/orders/ORD-PEND-CANCEL/payment-proof",
        data={"payment_proof": (BytesIO(b"fake"), "proof.png")},
        content_type="multipart/form-data",
        follow_redirects=True,
    )
    assert resp_pending.status_code == 200
    assert "permintaan pembatalan yang menunggu persetujuan admin" in resp_pending.get_data(as_text=True).lower()

    resp_pay_canc = cust_client.post(
        "/orders/ORD-PAY-CANC/payment-proof",
        data={"payment_proof": (BytesIO(b"fake"), "proof.png")},
        content_type="multipart/form-data",
        follow_redirects=True,
    )
    assert resp_pay_canc.status_code == 200
    assert "tidak dapat diganti pada status saat ini" in resp_pay_canc.get_data(as_text=True).lower()

    with cancel_app.app_context():
        p_pend = Payment.query.filter_by(order_id="ORD-PEND-CANCEL").first()
        p_canc = Payment.query.filter_by(order_id="ORD-PAY-CANC").first()
        assert PaymentProof.query.filter_by(payment_id=p_pend.id).count() == 0
        assert PaymentProof.query.filter_by(payment_id=p_canc.id).count() == 0
        assert p_pend.status == "Menunggu Pembayaran"
        assert p_canc.status == "Dibatalkan"
