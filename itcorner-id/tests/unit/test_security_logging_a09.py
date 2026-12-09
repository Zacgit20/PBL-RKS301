import io
import logging
import os
import struct
import sys
import zlib
from decimal import Decimal
from unittest.mock import patch

import pytest
from flask import Flask
from flask_wtf.csrf import CSRFProtect
from werkzeug.security import generate_password_hash

sys.path.insert(
    0,
    os.path.abspath(os.path.join(os.path.dirname(__file__), "../..")),
)

os.environ.setdefault("FLASK_SECRET_KEY", "unit-test-secret-key-not-for-prod")
os.environ.setdefault("DB_PASSWORD", "unit-test-db-pass")
os.environ.setdefault("REDIS_PASSWORD", "unit-test-redis-pass")

from app.app import register_error_handlers
from app.extensions import db, limiter
from app.models import User, Product, Order, Payment
from app.routes import register_blueprints


def _make_png_bytes():
    def chunk(tag, data):
        return (
            struct.pack(">I", len(data))
            + tag
            + data
            + struct.pack(">I", zlib.crc32(tag + data) & 0xFFFFFFFF)
        )

    ihdr = struct.pack(">IIBBBBB", 1, 1, 8, 2, 0, 0, 0)
    idat = zlib.compress(b"\x00\xff\x00\x00")
    return b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR", ihdr) + chunk(b"IDAT", idat) + chunk(b"IEND", b"")


@pytest.fixture
def log_app(tmp_path):
    test_app = Flask(
        __name__,
        template_folder=os.path.abspath(
            os.path.join(os.path.dirname(__file__), "../../app/templates")
        ),
        static_folder=os.path.abspath(
            os.path.join(os.path.dirname(__file__), "../../app/static")
        ),
    )
    proof_dir = tmp_path / "payment_proofs"
    proof_dir.mkdir(parents=True, exist_ok=True)

    test_app.config.update(
        TESTING=True,
        SECRET_KEY="unit-test-secret-key",
        SQLALCHEMY_DATABASE_URI="sqlite:///:memory:",
        SQLALCHEMY_TRACK_MODIFICATIONS=False,
        WTF_CSRF_ENABLED=False,
        RATELIMIT_STORAGE_URI="memory://",
        PAYMENT_PROOF_UPLOAD_FOLDER=str(proof_dir),
    )

    db.init_app(test_app)
    CSRFProtect(test_app)
    prev_enabled = limiter.enabled
    limiter.enabled = False
    register_blueprints(test_app)
    register_error_handlers(test_app)

    with test_app.app_context():
        db.create_all()
        cust = User(
            name="Customer Logger",
            email="custlog@example.com",
            phone="081234567890",
            password_hash=generate_password_hash("Pass12345"),
            role="Pelanggan",
            status="Aktif",
        )
        prod = Product(
            sku="SKU-LOG-01",
            name="Monitor Uji Log",
            category="Monitor",
            brand="LG",
            price_num=Decimal("2000000"),
            stock=10,
            description="Monitor untuk uji logging",
            is_active=True,
        )
        db.session.add_all([cust, prod])
        db.session.commit()

    yield test_app

    with test_app.app_context():
        db.session.remove()
        db.drop_all()
    limiter.enabled = prev_enabled


def _checkout_payload():
    return {
        "nama_penerima": "Customer Logger",
        "telepon": "081234567890",
        "alamat_lengkap": "Jl. Pengujian Log No. 1",
        "provinsi": "DKI Jakarta",
        "kota": "Jakarta Selatan",
        "kecamatan": "Setiabudi",
        "kode_pos": "12910",
        "metode_pembayaran": "Transfer BCA",
    }


def test_checkout_success_and_failure_logging(log_app, caplog):
    c = log_app.test_client()
    with log_app.app_context():
        uid = User.query.filter_by(email="custlog@example.com").first().id
        pid = Product.query.filter_by(sku="SKU-LOG-01").first().id

    with c.session_transaction() as sess:
        sess["user_id"] = uid
        sess["role"] = "Pelanggan"
        sess["cart"] = [{"product_id": pid, "quantity": 1}]

    # 1. Checkout success logs CHECKOUT SUCCESS with User ID, Order ID, and IP
    with caplog.at_level(logging.INFO):
        r_ok = c.post("/checkout", data=_checkout_payload())
    assert r_ok.status_code == 302
    assert "/orders" in r_ok.headers.get("Location", "")
    assert f"CHECKOUT SUCCESS: User ID {uid} membuat pesanan ORD-" in caplog.text
    assert "dari IP 127.0.0.1" in caplog.text

    # 2. Checkout failure logs CHECKOUT FAILED and rolls back DB
    caplog.clear()
    with c.session_transaction() as sess:
        sess["cart"] = [{"product_id": pid, "quantity": 1}]

    with caplog.at_level(logging.ERROR), \
         patch.object(db.session, "commit", side_effect=RuntimeError("DB write error")), \
         patch.object(db.session, "rollback", wraps=db.session.rollback) as mock_rb:
        r_fail = c.post("/checkout", data=_checkout_payload())
    assert r_fail.status_code == 302
    assert "/checkout" in r_fail.headers.get("Location", "")
    assert mock_rb.called
    assert f"CHECKOUT FAILED: User ID {uid}" in caplog.text
    assert "IP 127.0.0.1" in caplog.text


def test_payment_proof_upload_success_and_invalid_logging(log_app, caplog):
    c = log_app.test_client()
    with log_app.app_context():
        uid = User.query.filter_by(email="custlog@example.com").first().id
        order = Order(
            id="ORD-LOGTEST-01",
            user_id=uid,
            total_amount=Decimal("2000000"),
            shipping_fee=Decimal("0"),
            status="Menunggu Pembayaran",
            recipient_name="Customer Logger",
            recipient_phone="081234567890",
            shipping_address="Jl. Log",
            province="DKI",
            city="Jakarta",
            district="Setiabudi",
            postal_code="12910",
        )
        pay = Payment(
            id="PAY-LOGTEST-01",
            user_id=uid,
            order_id=order.id,
            amount_num=Decimal("2000000"),
            method="Transfer BCA",
            status="Menunggu Pembayaran",
        )
        db.session.add_all([order, pay])
        db.session.commit()

    with c.session_transaction() as sess:
        sess["user_id"] = uid
        sess["role"] = "Pelanggan"

    # 1. Invalid file -> warning log
    with caplog.at_level(logging.WARNING):
        r_bad = c.post(
            "/orders/ORD-LOGTEST-01/payment-proof",
            data={"payment_proof": (io.BytesIO(b"not-an-image-payload"), "fake.png")},
            content_type="multipart/form-data",
        )
    assert r_bad.status_code == 302
    assert f"PAYMENT PROOF REJECTED: User ID {uid}, order ORD-LOGTEST-01, IP 127.0.0.1" in caplog.text
    assert "not-an-image-payload" not in caplog.text

    # 2. Valid PNG -> info log
    caplog.clear()
    with caplog.at_level(logging.INFO):
        r_ok = c.post(
            "/orders/ORD-LOGTEST-01/payment-proof",
            data={"payment_proof": (io.BytesIO(_make_png_bytes()), "valid.png")},
            content_type="multipart/form-data",
        )
    assert r_ok.status_code == 302
    assert f"PAYMENT PROOF UPLOADED: User ID {uid} mengunggah bukti untuk order ORD-LOGTEST-01 dari IP 127.0.0.1" in caplog.text


def test_csrf_and_http_500_error_handlers(caplog):
    err_app = Flask(__name__)
    err_app.config.update(
        TESTING=False,
        PROPAGATE_EXCEPTIONS=False,
        SECRET_KEY="err-handler-secret",
        WTF_CSRF_ENABLED=True,
    )
    CSRFProtect(err_app)
    register_error_handlers(err_app)

    @err_app.route("/csrf-target", methods=["POST"])
    def _csrf_target():
        return "ok", 200

    @err_app.route("/boom", methods=["GET"])
    def _boom():
        raise RuntimeError("SECRET_INTERNAL_DB_DETAILS_DO_NOT_LEAK")

    c = err_app.test_client()
    with c.session_transaction() as sess:
        sess["user_id"] = 42

    # 1. Missing/invalid CSRF -> 400 + warning log
    with caplog.at_level(logging.WARNING):
        r_csrf = c.post("/csrf-target", data={"foo": "bar"})
    assert r_csrf.status_code == 400
    assert "CSRF VALIDATION FAILED: path=/csrf-target, user_id=42, IP=127.0.0.1" in caplog.text

    # 2. Unhandled 500 -> 500 + exception log, no internal details leaked to user
    caplog.clear()
    with caplog.at_level(logging.ERROR):
        r_500 = c.get("/boom")
    assert r_500.status_code == 500
    body_500 = r_500.get_data(as_text=True)
    assert "SECRET_INTERNAL_DB_DETAILS_DO_NOT_LEAK" not in body_500
    assert "Traceback" not in body_500
    assert "INTERNAL SERVER ERROR: path=/boom, user_id=42, IP=127.0.0.1" in caplog.text
