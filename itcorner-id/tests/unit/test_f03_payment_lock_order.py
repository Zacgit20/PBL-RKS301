import os
import sys
from decimal import Decimal
from io import BytesIO
from unittest.mock import patch

sys.path.insert(
    0,
    os.path.abspath(os.path.join(os.path.dirname(__file__), "../..")),
)

import pytest
from flask import Flask
from flask_sqlalchemy.query import Query
from werkzeug.security import generate_password_hash

os.environ.setdefault("FLASK_SECRET_KEY", "unit-test-secret-key-not-for-prod")
os.environ.setdefault("DB_PASSWORD", "unit-test-db-pass")
os.environ.setdefault("REDIS_PASSWORD", "unit-test-redis-pass")

from app.extensions import csrf, db, limiter, mail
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
def f03_app():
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
        MIDTRANS_ENABLED=True,
        MIDTRANS_IS_PRODUCTION=False,
    )

    db.init_app(test_app)
    csrf.init_app(test_app)
    mail.init_app(test_app)

    prev_enabled = limiter.enabled
    limiter.enabled = False
    register_blueprints(test_app)

    with test_app.app_context():
        db.create_all()

        customer = User(
            name="Customer F03",
            email="cust.f03@example.com",
            phone="081234567890",
            password_hash=generate_password_hash("Password123!"),
            role="Pelanggan",
            status="Aktif",
        )
        admin = User(
            name="Admin F03",
            email="admin.f03@example.com",
            phone="081234567899",
            password_hash=generate_password_hash("AdminPass123!"),
            role="Admin",
            status="Aktif",
        )
        product = Product(
            sku="ITC-F03-01",
            name="Keyboard Mekanik Uji",
            category="Aksesori",
            price_num=Decimal("500000.00"),
            stock=10,
            specs="Hot-swappable",
            image="uploads/products/test.jpg",
            is_active=True,
        )
        db.session.add_all([customer, admin, product])
        db.session.commit()

    yield test_app

    with test_app.app_context():
        db.session.remove()
        db.drop_all()
    limiter.enabled = prev_enabled


def _login_admin(client, admin_id):
    with client.session_transaction() as sess:
        sess["user_id"] = admin_id
        sess["role"] = "Admin"


def _login_customer(client, customer_id):
    with client.session_transaction() as sess:
        sess["user_id"] = customer_id
        sess["role"] = "Pelanggan"


def _seed_payment(
    app,
    order_id="ORD-F03-01",
    payment_id="PAY-F03-01",
    method="Transfer Bank",
    order_status="Menunggu Pembayaran",
    payment_status="Menunggu Approval",
    proof_status="Menunggu",
    with_pending_cancel=False,
    payment_amount=None,
):
    with app.app_context():
        customer = User.query.filter_by(email="cust.f03@example.com").first()
        admin = User.query.filter_by(email="admin.f03@example.com").first()
        product = Product.query.first()
        shipping_fee = Decimal("35000.00")
        order_total = product.price_num + shipping_fee

        order = Order(
            id=order_id,
            user_id=customer.id,
            total_amount=order_total,
            shipping_fee=shipping_fee,
            status=order_status,
            recipient_name=customer.name,
            recipient_phone=customer.phone,
            shipping_address="Jl. Sudirman No. 1",
            province="Kepulauan Riau",
            city="Batam",
            district="Batam Kota",
            postal_code="29444",
        )
        db.session.add(order)
        db.session.flush()
        db.session.add(
            OrderItem(
                order_id=order.id,
                product_id=product.id,
                quantity=1,
                price_at_purchase=product.price_num,
            )
        )
        payment = Payment(
            id=payment_id,
            user_id=customer.id,
            order_id=order.id,
            amount_num=payment_amount if payment_amount is not None else order_total,
            method=method,
            status=payment_status,
        )
        db.session.add(payment)
        db.session.flush()

        if proof_status is not None:
            db.session.add(
                PaymentProof(
                    payment_id=payment.id,
                    filename=f"proof_{payment.id}.jpg",
                    review_status=proof_status,
                )
            )

        if with_pending_cancel:
            db.session.add(
                OrderCancellationRequest(
                    order_id=order.id,
                    user_id=customer.id,
                    reason_category="Berubah pikiran",
                    previous_order_status=order_status,
                    status="Menunggu Persetujuan",
                    stock_restored=False,
                )
            )

        db.session.commit()
        return admin.id, customer.id, order.id, payment.id


def test_process_payment_action_locks_order_before_payment_on_approve(f03_app):
    """Buktikan urutan with_for_update adalah Order -> Payment -> PaymentProof -> OrderCancellationRequest."""
    admin_id, _, order_id, payment_id = _seed_payment(f03_app)
    client = f03_app.test_client()
    _login_admin(client, admin_id)

    locked_tables = []
    orig_with_for_update = Query.with_for_update

    def spy_with_for_update(self, *args, **kwargs):
        entity_tables = [
            desc["entity"].__tablename__
            for desc in self.column_descriptions
            if desc.get("entity") is not None and hasattr(desc["entity"], "__tablename__")
        ]
        locked_tables.extend(entity_tables)
        return orig_with_for_update(self, *args, **kwargs)

    with patch.object(Query, "with_for_update", autospec=True, side_effect=spy_with_for_update):
        resp = client.post(
            "/admin/payments/action",
            data={"payment_id": payment_id, "action": "approve"},
            follow_redirects=True,
        )

    assert resp.status_code == 200
    assert "pembayaran disetujui" in resp.get_data(as_text=True).lower()
    assert locked_tables == [
        "orders",
        "payments",
        "payment_proofs",
        "order_cancellation_requests",
    ]

    with f03_app.app_context():
        assert db.session.get(Order, order_id).status == "Diproses"
        assert db.session.get(Payment, payment_id).status == "Disetujui"
        proof = PaymentProof.query.filter_by(payment_id=payment_id).first()
        assert proof.review_status == "Disetujui"
        assert proof.reviewed_by == admin_id


def test_process_payment_action_locks_order_before_payment_on_reject(f03_app):
    """Buktikan urutan lock saat reject adalah Order -> Payment -> PaymentProof."""
    admin_id, _, order_id, payment_id = _seed_payment(
        f03_app, order_id="ORD-F03-REJ", payment_id="PAY-F03-REJ"
    )
    client = f03_app.test_client()
    _login_admin(client, admin_id)

    locked_tables = []
    orig_with_for_update = Query.with_for_update

    def spy_with_for_update(self, *args, **kwargs):
        entity_tables = [
            desc["entity"].__tablename__
            for desc in self.column_descriptions
            if desc.get("entity") is not None and hasattr(desc["entity"], "__tablename__")
        ]
        locked_tables.extend(entity_tables)
        return orig_with_for_update(self, *args, **kwargs)

    with patch.object(Query, "with_for_update", autospec=True, side_effect=spy_with_for_update):
        resp = client.post(
            "/admin/payments/action",
            data={
                "payment_id": payment_id,
                "action": "reject",
                "reason": "Bukti transfer buram",
            },
            follow_redirects=True,
        )

    assert resp.status_code == 200
    assert "pembayaran ditolak" in resp.get_data(as_text=True).lower()
    assert locked_tables == ["orders", "payments", "payment_proofs"]

    with f03_app.app_context():
        assert db.session.get(Order, order_id).status == "Menunggu Pembayaran"
        assert db.session.get(Payment, payment_id).status == "Ditolak"
        proof = PaymentProof.query.filter_by(payment_id=payment_id).first()
        assert proof.review_status == "Ditolak"
        assert proof.rejection_reason == "Bukti transfer buram"


def test_process_payment_action_f01_guards_and_rollback(f03_app):
    """Pertahankan seluruh guard F-01 (Perlu Rekonsiliasi & Midtrans Snap) dengan rollback."""
    admin_id, _, _, pay_recon = _seed_payment(
        f03_app,
        order_id="ORD-F03-REC",
        payment_id="PAY-F03-REC",
        order_status="Dibatalkan",
        payment_status="Perlu Rekonsiliasi",
    )
    _, _, _, pay_mid = _seed_payment(
        f03_app,
        order_id="ORD-F03-MID",
        payment_id="PAY-F03-MID",
        method="Midtrans Snap",
        payment_status="Menunggu Approval",
    )
    client = f03_app.test_client()
    _login_admin(client, admin_id)

    with patch("app.routes.admin.db.session.rollback", wraps=db.session.rollback) as spy_rb:
        r_recon = client.post(
            "/admin/payments/action",
            data={"payment_id": pay_recon, "action": "approve"},
            follow_redirects=True,
        )
        r_mid = client.post(
            "/admin/payments/action",
            data={"payment_id": pay_mid, "action": "reject", "reason": "Tolak manual"},
            follow_redirects=True,
        )

    assert "perlu rekonsiliasi" in r_recon.get_data(as_text=True).lower()
    assert "midtrans snap" in r_mid.get_data(as_text=True).lower()
    assert spy_rb.call_count >= 2


def test_process_payment_action_early_returns_roll_back_consistently(f03_app):
    """Semua early return setelah lock harus memanggil rollback agar lock dilepas bersih."""
    admin_id, _, ord_bad_status, pay_bad_status = _seed_payment(
        f03_app,
        order_id="ORD-F03-STAT",
        payment_id="PAY-F03-STAT",
        order_status="Dibatalkan",
        payment_status="Menunggu Approval",
    )
    _, _, _, pay_no_proof = _seed_payment(
        f03_app,
        order_id="ORD-F03-NPF",
        payment_id="PAY-F03-NPF",
        proof_status=None,
    )
    _, _, _, pay_cancel = _seed_payment(
        f03_app,
        order_id="ORD-F03-CNC",
        payment_id="PAY-F03-CNC",
        with_pending_cancel=True,
    )
    _, _, _, pay_mismatch = _seed_payment(
        f03_app,
        order_id="ORD-F03-AMT",
        payment_id="PAY-F03-AMT",
        payment_amount=Decimal("1000.00"),
    )

    client = f03_app.test_client()
    _login_admin(client, admin_id)

    cases = [
        ({"payment_id": pay_bad_status, "action": "approve"}, "status pesanan tidak memungkinkan"),
        ({"payment_id": pay_no_proof, "action": "approve"}, "bukti transfer belum tersedia"),
        ({"payment_id": pay_cancel, "action": "approve"}, "permintaan pembatalan yang menunggu persetujuan"),
        ({"payment_id": pay_mismatch, "action": "approve"}, "nominal invoice tidak cocok"),
    ]

    for payload, expected_text in cases:
        with patch("app.routes.admin.db.session.rollback", wraps=db.session.rollback) as spy_rb:
            resp = client.post("/admin/payments/action", data=payload, follow_redirects=True)
        assert resp.status_code == 200
        assert expected_text in resp.get_data(as_text=True).lower()
        assert spy_rb.call_count >= 1

    # Nonexistent payment_id & reject without reason
    r_missing = client.post(
        "/admin/payments/action",
        data={"payment_id": "PAY-TIDAK-ADA", "action": "approve"},
        follow_redirects=True,
    )
    assert "pembayaran tidak ditemukan" in r_missing.get_data(as_text=True).lower()

    r_no_reason = client.post(
        "/admin/payments/action",
        data={"payment_id": pay_no_proof, "action": "reject", "reason": ""},
        follow_redirects=True,
    )
    assert "alasan penolakan wajib diisi" in r_no_reason.get_data(as_text=True).lower()

    with f03_app.app_context():
        assert db.session.get(Order, ord_bad_status).status == "Dibatalkan"
        assert db.session.get(Payment, pay_bad_status).status == "Menunggu Approval"
        assert db.session.get(Payment, pay_mismatch).status == "Menunggu Approval"


@pytest.mark.parametrize(
    "case_name,form_data,expected_flash",
    [
        (
            "missing_file",
            {},
            "pilih gambar bukti transfer terlebih dahulu.",
        ),
        (
            "blank_filename",
            {"payment_proof": (BytesIO(b""), "")},
            "pilih gambar bukti transfer terlebih dahulu.",
        ),
        (
            "zero_byte_file",
            {"payment_proof": (BytesIO(b""), "empty.png")},
            "file gambar kosong.",
        ),
    ],
)
def test_upload_payment_proof_empty_or_missing_calls_rollback(
    f03_app,
    case_name,
    form_data,
    expected_flash,
):
    """Pastikan file tidak dikirim, filename kosong, dan file 0-byte selalu memanggil rollback eksplisit."""
    _, customer_id, order_id, payment_id = _seed_payment(
        f03_app,
        order_id=f"ORD-F03-{case_name.upper()}",
        payment_id=f"PAY-F03-{case_name.upper()}",
        order_status="Menunggu Pembayaran",
        payment_status="Menunggu Pembayaran",
        proof_status=None,
    )
    client = f03_app.test_client()
    _login_customer(client, customer_id)

    locked_tables = []
    orig_with_for_update = Query.with_for_update

    def spy_with_for_update(self, *args, **kwargs):
        entity_tables = [
            desc["entity"].__tablename__
            for desc in self.column_descriptions
            if desc.get("entity") is not None and hasattr(desc["entity"], "__tablename__")
        ]
        locked_tables.extend(entity_tables)
        return orig_with_for_update(self, *args, **kwargs)

    post_kwargs = {"follow_redirects": False}
    if form_data:
        post_kwargs["content_type"] = "multipart/form-data"

    with patch.object(Query, "with_for_update", autospec=True, side_effect=spy_with_for_update), patch(
        "app.routes.customer.db.session.rollback",
        wraps=db.session.rollback,
    ) as spy_rb:
        resp = client.post(
            f"/orders/{order_id}/payment-proof",
            data=form_data,
            **post_kwargs,
        )

    assert resp.status_code == 302
    assert resp.headers["Location"].endswith(f"/orders/{order_id}")
    assert locked_tables == [
        "orders",
        "payments",
        "order_cancellation_requests",
    ]
    assert spy_rb.call_count >= 1

    with client.session_transaction() as sess:
        flashes = [msg.lower() for _, msg in sess.get("_flashes", [])]
    assert any(expected_flash in msg for msg in flashes), f"Unexpected flashes: {flashes}"

    with f03_app.app_context():
        assert db.session.get(Order, order_id).status == "Menunggu Pembayaran"
        assert db.session.get(Payment, payment_id).status == "Menunggu Pembayaran"
        assert PaymentProof.query.filter_by(payment_id=payment_id).count() == 0
