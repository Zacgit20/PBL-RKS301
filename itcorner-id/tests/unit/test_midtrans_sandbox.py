import hashlib
import os
import sys
from decimal import Decimal
from unittest.mock import MagicMock, patch

sys.path.insert(
    0,
    os.path.abspath(os.path.join(os.path.dirname(__file__), "../..")),
)

import pytest
import requests
from flask import Flask
from flask_wtf.csrf import CSRFProtect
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
    Product,
    User,
)
from app.routes import register_blueprints

TEST_SERVER_KEY = "SB-Mid-server-UNITTEST-ONLY-KEY"
TEST_CLIENT_KEY = "SB-Mid-client-UNITTEST-ONLY-KEY"


def _make_signature(order_id, status_code, gross_amount, server_key=TEST_SERVER_KEY):
    raw = f"{order_id}{status_code}{gross_amount}{server_key}"
    return hashlib.sha512(raw.encode("utf-8")).hexdigest()


@pytest.fixture
def midtrans_app():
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
        MIDTRANS_SERVER_KEY=TEST_SERVER_KEY,
        MIDTRANS_CLIENT_KEY=TEST_CLIENT_KEY,
    )

    db.init_app(test_app)
    csrf.init_app(test_app)
    mail.init_app(test_app)

    prev_enabled = limiter.enabled
    limiter.enabled = False
    register_blueprints(test_app)

    with test_app.app_context():
        db.create_all()
        cust_a = User(
            name="Customer Midtrans A",
            email="midtrans.a@example.com",
            phone="081234567890",
            password_hash=generate_password_hash("Password123!"),
            role="Pelanggan",
            status="Aktif",
        )
        cust_b = User(
            name="Customer Midtrans B",
            email="midtrans.b@example.com",
            phone="081234567891",
            password_hash=generate_password_hash("Password123!"),
            role="Pelanggan",
            status="Aktif",
        )
        admin_user = User(
            name="Admin Midtrans",
            email="admin.mid@example.com",
            phone="081234567899",
            password_hash=generate_password_hash("AdminPass123!"),
            role="Admin",
            status="Aktif",
        )
        product = Product(
            sku="ITC-MID-01",
            name="Laptop Gaming Uji",
            category="Laptop",
            price_num=Decimal("2000000.00"),
            stock=10,
            specs="SSD 512GB",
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


def _login(client, user_id, role="Pelanggan"):
    with client.session_transaction() as sess:
        sess["user_id"] = user_id
        sess["role"] = role


def _seed_midtrans_order(app, order_id="ORD-MID-1001", method="Midtrans Snap", qty=2):
    with app.app_context():
        user = User.query.filter_by(email="midtrans.a@example.com").first()
        product = Product.query.first()
        product.stock -= qty
        total = (product.price_num * qty) + Decimal("35000.00")

        order = Order(
            id=order_id,
            user_id=user.id,
            total_amount=total,
            shipping_fee=Decimal("35000.00"),
            status="Menunggu Pembayaran",
            recipient_name=user.name,
            recipient_phone=user.phone,
            shipping_address="Jl. Batam Center No. 1",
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
                quantity=qty,
                price_at_purchase=product.price_num,
            )
        )
        db.session.add(
            Payment(
                id=f"PAY-{order_id}",
                user_id=user.id,
                order_id=order.id,
                amount_num=total,
                method=method,
                status="Menunggu Pembayaran",
                snap_token="snap-token-seed-123" if method == "Midtrans Snap" else None,
                snap_redirect_url="https://app.sandbox.midtrans.com/snap/v4/redirection/snap-token-seed-123" if method == "Midtrans Snap" else None,
            )
        )
        db.session.commit()
        return user.id, total


def test_checkout_with_midtrans_creates_order_and_snap_token(midtrans_app):
    with midtrans_app.app_context():
        user = User.query.filter_by(email="midtrans.a@example.com").first()
        product = Product.query.first()
        user_id, product_id = user.id, product.id

    client = midtrans_app.test_client()
    _login(client, user_id)
    with client.session_transaction() as sess:
        sess["cart"] = [{"product_id": product_id, "quantity": 1}]

    mock_resp = MagicMock()
    mock_resp.status_code = 201
    mock_resp.json.return_value = {
        "token": "snap-sandbox-token-abc",
        "redirect_url": "https://app.sandbox.midtrans.com/snap/v4/redirection/snap-sandbox-token-abc",
    }

    with patch("app.utils.midtrans_service.requests.post", return_value=mock_resp) as mock_post:
        resp = client.post(
            "/checkout",
            data={
                "nama_penerima": "Customer Midtrans A",
                "telepon": "081234567890",
                "alamat_lengkap": "Jl. Sudirman No. 5",
                "provinsi": "Kepulauan Riau",
                "kota": "Batam",
                "kecamatan": "Batam Kota",
                "kode_pos": "29444",
                "metode_pembayaran": "Midtrans Snap",
            },
            follow_redirects=False,
        )

    assert resp.status_code == 302
    assert "/orders/" in resp.headers["Location"]
    assert "pay=1" in resp.headers["Location"]

    assert mock_post.call_count == 1
    assert mock_post.call_args[0][0] == "https://app.sandbox.midtrans.com/snap/v1/transactions"
    assert mock_post.call_args[1]["auth"] == (TEST_SERVER_KEY, "")

    detail_resp = client.get(resp.headers["Location"])
    assert detail_resp.status_code == 200
    body = detail_resp.get_data(as_text=True)

    assert "Bayar Sekarang (Midtrans Snap)" in body
    assert "Buka Halaman Snap Simulator" in body
    assert "https://app.sandbox.midtrans.com/snap/snap.js" in body
    assert TEST_CLIENT_KEY in body
    assert TEST_SERVER_KEY not in body

    with midtrans_app.app_context():
        assert Product.query.first().stock == 9
        payment = Payment.query.first()
        assert payment.method == "Midtrans Snap"
        assert payment.snap_token == "snap-sandbox-token-abc"


def test_checkout_when_midtrans_disabled_rejects_midtrans(midtrans_app):
    midtrans_app.config["MIDTRANS_ENABLED"] = False
    with midtrans_app.app_context():
        user = User.query.filter_by(email="midtrans.a@example.com").first()
        product = Product.query.first()
        user_id, product_id = user.id, product.id

    client = midtrans_app.test_client()
    _login(client, user_id)
    with client.session_transaction() as sess:
        sess["cart"] = [{"product_id": product_id, "quantity": 1}]

    checkout_page = client.get("/checkout").get_data(as_text=True)
    assert "Midtrans Snap" not in checkout_page

    resp = client.post(
        "/checkout",
        data={
            "nama_penerima": "Customer Midtrans A",
            "telepon": "081234567890",
            "alamat_lengkap": "Jl. Sudirman No. 5",
            "provinsi": "Kepulauan Riau",
            "kota": "Batam",
            "kecamatan": "Batam Kota",
            "kode_pos": "29444",
            "metode_pembayaran": "Midtrans Snap",
        },
        follow_redirects=True,
    )
    assert "Metode pembayaran tidak valid." in resp.get_data(as_text=True)


@pytest.mark.parametrize(
    "tx_status,fraud_status,status_code,expected_pay,expected_order,expected_stock",
    [
        ("settlement", None, "200", "Disetujui", "Diproses", 8),
        ("capture", "accept", "200", "Disetujui", "Diproses", 8),
        ("capture", "challenge", "200", "Menunggu Approval", "Menunggu Pembayaran", 8),
        ("pending", None, "201", "Menunggu Pembayaran", "Menunggu Pembayaran", 8),
        ("deny", "deny", "202", "Ditolak", "Dibatalkan", 10),
        ("failure", None, "200", "Ditolak", "Dibatalkan", 10),
        ("cancel", None, "200", "Dibatalkan", "Dibatalkan", 10),
        ("expire", None, "202", "Dibatalkan", "Dibatalkan", 10),
    ],
)
def test_midtrans_webhook_status_mappings(
    midtrans_app,
    tx_status,
    fraud_status,
    status_code,
    expected_pay,
    expected_order,
    expected_stock,
):
    _, total = _seed_midtrans_order(midtrans_app, order_id="ORD-MID-MAP", qty=2)
    gross_str = f"{int(total)}.00"

    payload = {
        "order_id": "ORD-MID-MAP",
        "status_code": status_code,
        "gross_amount": gross_str,
        "transaction_status": tx_status,
        "transaction_id": "tx-mid-001",
        "payment_type": "bank_transfer",
        "signature_key": _make_signature("ORD-MID-MAP", status_code, gross_str),
    }
    if fraud_status is not None:
        payload["fraud_status"] = fraud_status

    client = midtrans_app.test_client()
    resp = client.post("/payments/midtrans/notification", json=payload)
    assert resp.status_code == 200

    with midtrans_app.app_context():
        order = db.session.get(Order, "ORD-MID-MAP")
        payment = Payment.query.filter_by(order_id="ORD-MID-MAP").first()
        assert payment.status == expected_pay
        assert order.status == expected_order
        assert payment.midtrans_transaction_status == tx_status
        assert Product.query.first().stock == expected_stock


def test_midtrans_webhook_rejects_invalid_signature_amount_unknown_and_manual(midtrans_app):
    _, total = _seed_midtrans_order(midtrans_app, order_id="ORD-MID-SEC", qty=1)
    _seed_midtrans_order(midtrans_app, order_id="ORD-MANUAL-SEC", method="Transfer BCA", qty=1)
    gross_str = f"{int(total)}.00"

    client = midtrans_app.test_client()

    # 1. Invalid signature -> 403
    bad_sig = client.post(
        "/payments/midtrans/notification",
        json={
            "order_id": "ORD-MID-SEC",
            "status_code": "200",
            "gross_amount": gross_str,
            "transaction_status": "settlement",
            "signature_key": "deadbeef" * 16,
        },
    )
    assert bad_sig.status_code == 403

    # 2. Wrong amount -> 400
    wrong_amt = client.post(
        "/payments/midtrans/notification",
        json={
            "order_id": "ORD-MID-SEC",
            "status_code": "200",
            "gross_amount": "1000.00",
            "transaction_status": "settlement",
            "signature_key": _make_signature("ORD-MID-SEC", "200", "1000.00"),
        },
    )
    assert wrong_amt.status_code == 400

    # 3. Unknown order_id -> 404
    unknown = client.post(
        "/payments/midtrans/notification",
        json={
            "order_id": "ORD-UNKNOWN-999",
            "status_code": "200",
            "gross_amount": gross_str,
            "transaction_status": "settlement",
            "signature_key": _make_signature("ORD-UNKNOWN-999", "200", gross_str),
        },
    )
    assert unknown.status_code == 404

    # 4. Manual bank transfer order -> 400
    manual_amt = "2035000.00"
    manual_target = client.post(
        "/payments/midtrans/notification",
        json={
            "order_id": "ORD-MANUAL-SEC",
            "status_code": "200",
            "gross_amount": manual_amt,
            "transaction_status": "settlement",
            "signature_key": _make_signature("ORD-MANUAL-SEC", "200", manual_amt),
        },
    )
    assert manual_target.status_code == 400

    with midtrans_app.app_context():
        assert db.session.get(Order, "ORD-MID-SEC").status == "Menunggu Pembayaran"
        assert db.session.get(Order, "ORD-MANUAL-SEC").status == "Menunggu Pembayaran"


def test_midtrans_webhook_idempotency_and_out_of_order(midtrans_app):
    _, total = _seed_midtrans_order(midtrans_app, order_id="ORD-MID-IDEM", qty=2)
    gross_str = f"{int(total)}.00"
    client = midtrans_app.test_client()

    # Duplicate settlement + late out-of-order pending/deny must NOT downgrade
    for tx_status, code in (("settlement", "200"), ("settlement", "200"), ("pending", "201"), ("deny", "202")):
        resp = client.post(
            "/payments/midtrans/notification",
            json={
                "order_id": "ORD-MID-IDEM",
                "status_code": code,
                "gross_amount": gross_str,
                "transaction_status": tx_status,
                "signature_key": _make_signature("ORD-MID-IDEM", code, gross_str),
            },
        )
        assert resp.status_code == 200

    with midtrans_app.app_context():
        order = db.session.get(Order, "ORD-MID-IDEM")
        payment = Payment.query.filter_by(order_id="ORD-MID-IDEM").first()
        assert order.status == "Diproses"
        assert payment.status == "Disetujui"
        assert Product.query.first().stock == 8

    # Duplicate cancel/expire must restore stock ONCE
    _, total_exp = _seed_midtrans_order(midtrans_app, order_id="ORD-MID-EXP2", qty=2)
    exp_gross = f"{int(total_exp)}.00"
    for tx_status in ("expire", "expire", "cancel"):
        resp = client.post(
            "/payments/midtrans/notification",
            json={
                "order_id": "ORD-MID-EXP2",
                "status_code": "202",
                "gross_amount": exp_gross,
                "transaction_status": tx_status,
                "signature_key": _make_signature("ORD-MID-EXP2", "202", exp_gross),
            },
        )
        assert resp.status_code == 200

    with midtrans_app.app_context():
        assert Product.query.first().stock == 8  # 10 - 2 (ORD-MID-IDEM) - 2 (ORD-MID-EXP2) + 2 restored once


def test_cancelled_order_not_reactivated_and_manual_guards(midtrans_app):
    user_id, total = _seed_midtrans_order(midtrans_app, order_id="ORD-MID-CANC", qty=2)
    gross_str = f"{int(total)}.00"
    client = midtrans_app.test_client()
    _login(client, user_id)

    # Customer auto-cancels within 15 min -> stock back to 10
    cancel_resp = client.post(
        "/orders/ORD-MID-CANC/cancel",
        data={"reason_category": "Berubah pikiran", "reason_detail": ""},
        follow_redirects=True,
    )
    assert cancel_resp.status_code == 200

    # Late Midtrans settlement arrives -> MUST NOT reactivate cancelled order
    late_resp = client.post(
        "/payments/midtrans/notification",
        json={
            "order_id": "ORD-MID-CANC",
            "status_code": "200",
            "gross_amount": gross_str,
            "transaction_status": "settlement",
            "signature_key": _make_signature("ORD-MID-CANC", "200", gross_str),
        },
    )
    assert late_resp.status_code == 200

    with midtrans_app.app_context():
        order = db.session.get(Order, "ORD-MID-CANC")
        payment = Payment.query.filter_by(order_id="ORD-MID-CANC").first()
        assert order.status == "Dibatalkan"
        assert payment.status == "Dibatalkan"
        assert Product.query.first().stock == 10

    # Other customer cannot create snap token for customer A's order
    with midtrans_app.app_context():
        cust_b = User.query.filter_by(email="midtrans.b@example.com").first()
        cust_b_id = cust_b.id
    _login(client, cust_b_id)
    assert client.post("/orders/ORD-MID-CANC/midtrans/token").status_code == 404


def test_manual_transfer_and_pdf_invoice_remain_intact(midtrans_app):
    with midtrans_app.app_context():
        user = User.query.filter_by(email="midtrans.a@example.com").first()
        product = Product.query.first()
        user_id, product_id = user.id, product.id

    client = midtrans_app.test_client()
    _login(client, user_id)
    with client.session_transaction() as sess:
        sess["cart"] = [{"product_id": product_id, "quantity": 1}]

    checkout_resp = client.post(
        "/checkout",
        data={
            "nama_penerima": "Customer Midtrans A",
            "telepon": "081234567890",
            "alamat_lengkap": "Jl. Sudirman No. 5",
            "provinsi": "Kepulauan Riau",
            "kota": "Batam",
            "kecamatan": "Batam Kota",
            "kode_pos": "29444",
            "metode_pembayaran": "Transfer BCA",
        },
        follow_redirects=False,
    )
    assert checkout_resp.status_code == 302
    assert checkout_resp.headers["Location"].endswith("/orders")

    with midtrans_app.app_context():
        order = Order.query.first()
        order_id = order.id
        payment = Payment.query.filter_by(order_id=order_id).first()
        assert payment.method == "Transfer BCA"

    pdf_resp = client.get(f"/orders/{order_id}/invoice")
    assert pdf_resp.status_code == 200
    assert pdf_resp.data.startswith(b"%PDF")


def test_midtrans_timeout_returns_safe_error_without_secret(midtrans_app):
    user_id, _ = _seed_midtrans_order(midtrans_app, order_id="ORD-MID-TOUT", qty=1)
    with midtrans_app.app_context():
        p = Payment.query.filter_by(order_id="ORD-MID-TOUT").first()
        p.snap_token = None
        db.session.commit()

    client = midtrans_app.test_client()
    _login(client, user_id)

    with patch(
        "app.utils.midtrans_service.requests.post",
        side_effect=requests.Timeout("timed out"),
    ):
        resp = client.post("/orders/ORD-MID-TOUT/midtrans/token")

    assert resp.status_code == 502
    body = resp.get_data(as_text=True)
    assert "timeout" in body.lower()
    assert TEST_SERVER_KEY not in body


def test_midtrans_rejected_payment_blocks_token_retry_and_prompts_new_order(midtrans_app):
    user_id, total = _seed_midtrans_order(midtrans_app, order_id="ORD-MID-REJ", qty=1)
    client = midtrans_app.test_client()

    gross_str = f"{int(total)}.00"
    deny_payload = {
        "order_id": "ORD-MID-REJ",
        "status_code": "202",
        "gross_amount": gross_str,
        "transaction_status": "deny",
        "fraud_status": "deny",
        "transaction_id": "tx-mid-rej-deny",
        "payment_type": "credit_card",
        "signature_key": _make_signature("ORD-MID-REJ", "202", gross_str),
    }
    resp_deny = client.post("/payments/midtrans/notification", json=deny_payload)
    assert resp_deny.status_code == 200

    with midtrans_app.app_context():
        p = Payment.query.filter_by(order_id="ORD-MID-REJ").first()
        o = db.session.get(Order, "ORD-MID-REJ")
        prod = Product.query.first()
        assert p.status == "Ditolak"
        assert o.status == "Dibatalkan"
        assert prod.stock == 10

    # Notification lanjutan (expire) tidak boleh mengembalikan stok dua kali
    expire_payload = {
        "order_id": "ORD-MID-REJ",
        "status_code": "202",
        "gross_amount": gross_str,
        "transaction_status": "expire",
        "transaction_id": "tx-mid-rej-exp",
        "payment_type": "credit_card",
        "signature_key": _make_signature("ORD-MID-REJ", "202", gross_str),
    }
    resp_exp = client.post("/payments/midtrans/notification", json=expire_payload)
    assert resp_exp.status_code == 200
    with midtrans_app.app_context():
        prod = Product.query.first()
        assert prod.stock == 10

    _login(client, user_id)

    with patch("app.utils.midtrans_service.requests.post") as mock_post:
        resp = client.post("/orders/ORD-MID-REJ/midtrans/token")
        mock_post.assert_not_called()

    assert resp.status_code == 400
    assert "buat pesanan baru" in resp.get_json()["error"].lower()

    detail_resp = client.get("/orders/ORD-MID-REJ")
    assert detail_resp.status_code == 200
    html = detail_resp.get_data(as_text=True)
    assert "buat pesanan baru" in html.lower()
    assert 'id="pay-midtrans-btn"' not in html
    assert "snap/snap.js" not in html


def test_manual_transfer_rejected_payment_still_allows_reupload(midtrans_app):
    user_id, _ = _seed_midtrans_order(midtrans_app, order_id="ORD-MAN-REJ", qty=1)
    with midtrans_app.app_context():
        p = Payment.query.filter_by(order_id="ORD-MAN-REJ").first()
        p.method = "Transfer BCA"
        p.status = "Ditolak"
        p.snap_token = None
        db.session.commit()

    client = midtrans_app.test_client()
    _login(client, user_id)

    detail_resp = client.get("/orders/ORD-MAN-REJ")
    assert detail_resp.status_code == 200
    html = detail_resp.get_data(as_text=True)
    assert 'name="payment_proof"' in html
    assert "buat pesanan baru" not in html.lower()


def test_order_detail_snap_ui_guards_for_load_failure_and_reopen(midtrans_app):
    user_id, _ = _seed_midtrans_order(midtrans_app, order_id="ORD-MID-UI", qty=1)
    with midtrans_app.app_context():
        p = Payment.query.filter_by(order_id="ORD-MID-UI").first()
        p.snap_token = "snap-token-ui-test"
        db.session.commit()

    client = midtrans_app.test_client()
    _login(client, user_id)

    detail_resp = client.get("/orders/ORD-MID-UI?pay=1")
    assert detail_resp.status_code == 200
    html = detail_resp.get_data(as_text=True)
    assert "__midtransSnapLoadFailed" in html
    assert "isSnapOpen" in html
    assert "resetButton()" in html
    assert "Skrip Midtrans Snap gagal dimuat di browser" in html


def test_midtrans_csrf_enforced_for_token_and_exempt_for_webhook(midtrans_app):
    import re

    user_id, total = _seed_midtrans_order(midtrans_app, order_id="ORD-MID-CSRF", qty=1)
    with midtrans_app.app_context():
        p = Payment.query.filter_by(order_id="ORD-MID-CSRF").first()
        p.snap_token = None
        db.session.commit()
    client = midtrans_app.test_client()
    _login(client, user_id)

    midtrans_app.config["WTF_CSRF_ENABLED"] = True
    try:
        resp_no_csrf = client.post("/orders/ORD-MID-CSRF/midtrans/token")
        assert resp_no_csrf.status_code == 400

        detail_resp = client.get("/orders/ORD-MID-CSRF")
        assert detail_resp.status_code == 200
        match = re.search(
            r'<meta\s+name="csrf-token"\s+content="([^"]+)"',
            detail_resp.get_data(as_text=True),
        )
        assert match is not None
        csrf_token = match.group(1)

        mock_resp = MagicMock()
        mock_resp.status_code = 201
        mock_resp.json.return_value = {"token": "snap-csrf-ok"}
        with patch("app.utils.midtrans_service.requests.post", return_value=mock_resp):
            resp_with_csrf = client.post(
                "/orders/ORD-MID-CSRF/midtrans/token",
                headers={"X-CSRFToken": csrf_token},
            )
        assert resp_with_csrf.status_code == 200
        assert resp_with_csrf.get_json()["snap_token"] == "snap-csrf-ok"

        gross_str = f"{int(total)}.00"
        webhook_payload = {
            "order_id": "ORD-MID-CSRF",
            "status_code": "200",
            "gross_amount": gross_str,
            "transaction_status": "settlement",
            "transaction_id": "tx-mid-csrf-settle",
            "payment_type": "qris",
            "signature_key": _make_signature("ORD-MID-CSRF", "200", gross_str),
        }
        resp_webhook = client.post("/payments/midtrans/notification", json=webhook_payload)
        assert resp_webhook.status_code == 200
    finally:
        midtrans_app.config["WTF_CSRF_ENABLED"] = False


def test_midtrans_webhook_pending_cancellation_holds_order_status_and_stock(midtrans_app):
    user_id, total = _seed_midtrans_order(midtrans_app, order_id="ORD-MID-HOLD", qty=2)
    with midtrans_app.app_context():
        cancel_req = OrderCancellationRequest(
            order_id="ORD-MID-HOLD",
            user_id=user_id,
            reason_category="Berubah pikiran",
            previous_order_status="Menunggu Pembayaran",
            status="Menunggu Persetujuan",
        )
        db.session.add(cancel_req)
        db.session.commit()

    client = midtrans_app.test_client()
    gross_str = f"{int(total)}.00"
    payload = {
        "order_id": "ORD-MID-HOLD",
        "status_code": "200",
        "gross_amount": gross_str,
        "transaction_status": "settlement",
        "transaction_id": "tx-mid-hold-settle",
        "payment_type": "bank_transfer",
        "signature_key": _make_signature("ORD-MID-HOLD", "200", gross_str),
    }
    resp = client.post("/payments/midtrans/notification", json=payload)
    assert resp.status_code == 200
    assert "menunggu peninjauan pembatalan admin" in resp.get_data(as_text=True).lower()

    with midtrans_app.app_context():
        order = db.session.get(Order, "ORD-MID-HOLD")
        payment = Payment.query.filter_by(order_id="ORD-MID-HOLD").first()
        prod = Product.query.first()
        assert order.status == "Menunggu Pembayaran"
        assert payment.status == "Disetujui"
        assert prod.stock == 8
