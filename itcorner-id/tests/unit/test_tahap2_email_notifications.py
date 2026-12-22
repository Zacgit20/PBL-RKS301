import os
import sys
from datetime import datetime, timezone
from decimal import Decimal
from unittest.mock import patch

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
from app.models import Order, OrderItem, Payment, PaymentProof, Product, User
from app.routes import register_blueprints


@pytest.fixture
def tahap2_app():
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
        MAIL_SERVER="mailpit",
        MAIL_PORT=1025,
        MAIL_USE_TLS=False,
        MAIL_USE_SSL=False,
        MAIL_DEFAULT_SENDER="noreply@itcorner.id",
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
        inactive_cust = User(
            name="Inactive Customer",
            email="inactive.cust@example.com",
            phone="081234567892",
            password_hash=generate_password_hash("Password123!"),
            role="Pelanggan",
            status="Nonaktif",
        )
        product = Product(
            sku="ITC-TEST-1",
            name="Laptop Uji",
            category="Laptop",
            price_num=Decimal("5000000.00"),
            stock=10,
            specs="RAM 16GB",
            image="uploads/products/test.jpg",
            is_active=True,
        )
        db.session.add_all([cust_a, cust_b, inactive_cust, product])
        db.session.commit()

    yield test_app

    with test_app.app_context():
        db.session.remove()
        db.drop_all()
    limiter.enabled = prev_enabled


def _create_order_with_payment(
    app,
    user_id,
    order_id,
    order_status,
    payment_status,
    proof_reviews=None,
):
    with app.app_context():
        product = Product.query.first()
        order = Order(
            id=order_id,
            user_id=user_id,
            total_amount=Decimal("5035000.00"),
            shipping_fee=Decimal("35000.00"),
            status=order_status,
            recipient_name="Penerima Uji",
            recipient_phone="081234567890",
            shipping_address="Jl. Uji No. 1",
            province="Kepulauan Riau",
            city="Batam",
            district="Batam Kota",
            postal_code="29444",
        )
        db.session.add(order)
        db.session.flush()

        item = OrderItem(
            order_id=order.id,
            product_id=product.id,
            quantity=1,
            price_at_purchase=Decimal("5000000.00"),
        )
        db.session.add(item)

        payment = Payment(
            id=f"PAY-{order_id}",
            user_id=user_id,
            order_id=order.id,
            amount_num=Decimal("5035000.00"),
            method="Transfer BCA",
            status=payment_status,
        )
        db.session.add(payment)
        db.session.flush()

        if proof_reviews:
            for idx, (review_status, reason) in enumerate(proof_reviews, start=1):
                proof = PaymentProof(
                    payment_id=payment.id,
                    filename=f"{order_id}_proof_{idx}.jpg",
                    review_status=review_status,
                    rejection_reason=reason,
                    uploaded_at=datetime.now(timezone.utc),
                )
                db.session.add(proof)

        db.session.commit()


def test_register_sends_welcome_email_to_mailpit(tahap2_app):
    client = tahap2_app.test_client()
    payload = {
        "fullname": "Siti Rahma",
        "email": "siti.rahma@example.com",
        "phone": "081234567895",
        "password": "Password123!",
        "confirm_password": "Password123!",
        "terms": "y",
    }

    with mail.record_messages() as outbox:
        resp = client.post("/register", data=payload, follow_redirects=False)

    assert resp.status_code == 302
    assert len(outbox) == 1
    assert outbox[0].recipients == ["siti.rahma@example.com"]
    assert "Registrasi Berhasil" in outbox[0].subject
    assert "/login" in outbox[0].body


def test_register_succeeds_even_when_smtp_fails(tahap2_app):
    client = tahap2_app.test_client()
    payload = {
        "fullname": "Andi Wijaya",
        "email": "andi.wijaya@example.com",
        "phone": "081234567896",
        "password": "Password123!",
        "confirm_password": "Password123!",
        "terms": "y",
    }

    with patch.object(mail, "send", side_effect=RuntimeError("SMTP unavailable")):
        resp = client.post("/register", data=payload, follow_redirects=True)

    assert resp.status_code == 200
    body = resp.get_data(as_text=True)
    assert "Registrasi berhasil. Silakan masuk menggunakan akun Anda." in body

    with tahap2_app.app_context():
        created = User.query.filter_by(email="andi.wijaya@example.com").first()
        assert created is not None
        assert created.status == "Aktif"


def test_activation_email_sent_for_inactive_user(tahap2_app):
    client = tahap2_app.test_client()
    with mail.record_messages() as outbox:
        resp = client.post(
            "/request-activation",
            data={
                "email": "inactive.cust@example.com",
                "password": "Password123!",
            },
            follow_redirects=False,
        )

    assert resp.status_code == 200
    assert len(outbox) == 1
    assert outbox[0].recipients == ["inactive.cust@example.com"]
    assert "Aktivasi Akun" in outbox[0].subject
    assert "/verify-activation/" in outbox[0].body


def test_existing_reset_password_email_sent_for_active_user(tahap2_app):
    client = tahap2_app.test_client()
    with mail.record_messages() as outbox:
        resp = client.post(
            "/forgot_password",
            data={"email": "cust.a@example.com"},
            follow_redirects=False,
        )

    assert resp.status_code == 200
    assert len(outbox) == 1
    assert outbox[0].recipients == ["cust.a@example.com"]
    assert "Reset Kata Sandi" in outbox[0].subject
    assert "/reset-password/" in outbox[0].body


@pytest.mark.parametrize(
    "order_status,payment_status,proofs,expected_event,expected_text",
    [
        (
            "Menunggu Pembayaran",
            "Menunggu Pembayaran",
            None,
            "checkout_success",
            "Checkout berhasil untuk pesanan ORD-TEST-1",
        ),
        (
            "Diproses",
            "Disetujui",
            [("Disetujui", None)],
            "payment_approved",
            "Pembayaran pesanan ORD-TEST-1 disetujui",
        ),
        (
            "Menunggu Pembayaran",
            "Ditolak",
            [("Ditolak", "Nominal transfer tidak sesuai")],
            "payment_rejected",
            "Nominal transfer tidak sesuai",
        ),
        (
            "Dikirim",
            "Disetujui",
            [("Disetujui", None)],
            "order_shipped",
            "Pesanan ORD-TEST-1 sedang dikirim",
        ),
    ],
)
def test_website_order_notifications_match_actual_status(
    tahap2_app,
    order_status,
    payment_status,
    proofs,
    expected_event,
    expected_text,
):
    with tahap2_app.app_context():
        cust_a = User.query.filter_by(email="cust.a@example.com").first()
        cust_a_id = cust_a.id

    _create_order_with_payment(
        tahap2_app,
        user_id=cust_a_id,
        order_id="ORD-TEST-1",
        order_status=order_status,
        payment_status=payment_status,
        proof_reviews=proofs,
    )

    client = tahap2_app.test_client()
    with client.session_transaction() as sess:
        sess["user_id"] = cust_a_id
        sess["role"] = "Pelanggan"

    with mail.record_messages() as outbox:
        orders_resp = client.get("/orders")
        detail_resp = client.get("/orders/ORD-TEST-1")

    assert len(outbox) == 0
    assert orders_resp.status_code == 200
    assert detail_resp.status_code == 200

    orders_body = orders_resp.get_data(as_text=True)
    detail_body = detail_resp.get_data(as_text=True)

    assert expected_text in orders_body
    assert f'data-order-notification="{expected_event}"' in detail_body
    assert expected_text in detail_body


def test_order_notifications_ownership_and_no_duplicates(tahap2_app):
    with tahap2_app.app_context():
        cust_a = User.query.filter_by(email="cust.a@example.com").first()
        cust_b = User.query.filter_by(email="cust.b@example.com").first()
        cust_a_id = cust_a.id
        cust_b_id = cust_b.id

    _create_order_with_payment(
        tahap2_app,
        user_id=cust_a_id,
        order_id="ORD-A-ONLY",
        order_status="Diproses",
        payment_status="Disetujui",
        proof_reviews=[
            ("Ditolak", "Foto buram"),
            ("Disetujui", None),
        ],
    )
    _create_order_with_payment(
        tahap2_app,
        user_id=cust_b_id,
        order_id="ORD-B-SECRET",
        order_status="Dikirim",
        payment_status="Disetujui",
        proof_reviews=[("Disetujui", None)],
    )

    client = tahap2_app.test_client()
    with client.session_transaction() as sess:
        sess["user_id"] = cust_a_id
        sess["role"] = "Pelanggan"

    orders_resp = client.get("/orders")
    assert orders_resp.status_code == 200
    orders_body = orders_resp.get_data(as_text=True)

    assert "ORD-B-SECRET" not in orders_body
    assert orders_body.count("Pembayaran pesanan ORD-A-ONLY disetujui") == 1
    assert "Foto buram" not in orders_body

    detail_resp = client.get("/orders/ORD-A-ONLY")
    detail_body = detail_resp.get_data(as_text=True)
    assert detail_body.count("Pembayaran pesanan ORD-A-ONLY disetujui") == 1

    forbidden_detail = client.get("/orders/ORD-B-SECRET")
    assert forbidden_detail.status_code == 404
