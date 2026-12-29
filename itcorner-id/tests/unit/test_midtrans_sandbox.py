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
import app.utils.midtrans_service as midtrans_service
from app.utils.midtrans_service import (
    ThreadSafeFakeRedis,
    _apply_midtrans_status_locked,
)

TEST_SERVER_KEY = "SB-Mid-server-UNITTEST-ONLY-KEY"
TEST_CLIENT_KEY = "SB-Mid-client-UNITTEST-ONLY-KEY"


def _apply_status(app, payload, expected_order_id=None):
    data = dict(payload)
    data.setdefault("currency", "IDR")
    target_id = expected_order_id if expected_order_id is not None else data.get("order_id")
    with app.app_context():
        status_code, _, message, _, _ = _apply_midtrans_status_locked(
            expected_order_id=target_id,
            payload=data,
            require_currency=True,
            strict_transaction_id=True,
            log_prefix="MIDTRANS POLL",
        )
        return status_code, message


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


def test_midtrans_status_sync_rejects_amount_unknown_manual_and_removed_webhook(midtrans_app):
    _, total = _seed_midtrans_order(midtrans_app, order_id="ORD-MID-SEC", qty=1)
    _seed_midtrans_order(midtrans_app, order_id="ORD-MANUAL-SEC", method="Transfer BCA", qty=1)
    gross_str = f"{int(total)}.00"

    client = midtrans_app.test_client()

    # 1. Removed webhook endpoint -> 404
    removed_resp = client.post(
        "/payments/midtrans/notification",
        json={
            "order_id": "ORD-MID-SEC",
            "status_code": "200",
            "gross_amount": gross_str,
            "transaction_status": "settlement",
        },
    )
    assert removed_resp.status_code == 404

    # 2. Wrong amount -> 400
    wrong_amt_code, _ = _apply_status(
        midtrans_app,
        {
            "order_id": "ORD-MID-SEC",
            "status_code": "200",
            "gross_amount": "1000.00",
            "transaction_status": "settlement",
        },
    )
    assert wrong_amt_code == 400

    # 3. Unknown order_id -> 404
    unknown_code, _ = _apply_status(
        midtrans_app,
        {
            "order_id": "ORD-UNKNOWN-999",
            "status_code": "200",
            "gross_amount": gross_str,
            "transaction_status": "settlement",
        },
    )
    assert unknown_code == 404

    # 4. Manual bank transfer order -> 400
    manual_amt = "2035000.00"
    manual_code, _ = _apply_status(
        midtrans_app,
        {
            "order_id": "ORD-MANUAL-SEC",
            "status_code": "200",
            "gross_amount": manual_amt,
            "transaction_status": "settlement",
        },
    )
    assert manual_code == 400

    with midtrans_app.app_context():
        assert db.session.get(Order, "ORD-MID-SEC").status == "Menunggu Pembayaran"
        assert db.session.get(Order, "ORD-MANUAL-SEC").status == "Menunggu Pembayaran"


def test_midtrans_status_idempotency_and_out_of_order(midtrans_app):
    _, total = _seed_midtrans_order(midtrans_app, order_id="ORD-MID-IDEM", qty=2)
    gross_str = f"{int(total)}.00"

    # Duplicate settlement + late out-of-order pending/deny must NOT downgrade
    for tx_status, code in (("settlement", "200"), ("settlement", "200"), ("pending", "201"), ("deny", "202")):
        res_code, _ = _apply_status(
            midtrans_app,
            {
                "order_id": "ORD-MID-IDEM",
                "status_code": code,
                "gross_amount": gross_str,
                "transaction_status": tx_status,
                "transaction_id": "tx-mid-idem-1",
            },
        )
        assert res_code == 200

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
        res_code, _ = _apply_status(
            midtrans_app,
            {
                "order_id": "ORD-MID-EXP2",
                "status_code": "202",
                "gross_amount": exp_gross,
                "transaction_status": tx_status,
                "transaction_id": "tx-mid-exp2-1",
            },
        )
        assert res_code == 200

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

    # Late Midtrans settlement arrives -> MUST NOT reactivate cancelled order, marks Perlu Rekonsiliasi
    late_code, _ = _apply_status(
        midtrans_app,
        {
            "order_id": "ORD-MID-CANC",
            "status_code": "200",
            "gross_amount": gross_str,
            "transaction_status": "settlement",
            "transaction_id": "tx-mid-canc-late",
        },
    )
    assert late_code == 200

    with midtrans_app.app_context():
        order = db.session.get(Order, "ORD-MID-CANC")
        payment = Payment.query.filter_by(order_id="ORD-MID-CANC").first()
        assert order.status == "Dibatalkan"
        assert payment.status == "Perlu Rekonsiliasi"
        assert payment.midtrans_transaction_status == "settlement"
        assert payment.midtrans_transaction_id == "tx-mid-canc-late"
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
    deny_code, _ = _apply_status(
        midtrans_app,
        {
            "order_id": "ORD-MID-REJ",
            "status_code": "202",
            "gross_amount": gross_str,
            "transaction_status": "deny",
            "fraud_status": "deny",
            "transaction_id": "tx-mid-rej-deny",
            "payment_type": "credit_card",
        },
    )
    assert deny_code == 200

    with midtrans_app.app_context():
        p = Payment.query.filter_by(order_id="ORD-MID-REJ").first()
        o = db.session.get(Order, "ORD-MID-REJ")
        prod = Product.query.first()
        assert p.status == "Ditolak"
        assert o.status == "Dibatalkan"
        assert prod.stock == 10

    # Sinkronisasi lanjutan (expire) tidak boleh mengembalikan stok dua kali
    exp_code, _ = _apply_status(
        midtrans_app,
        {
            "order_id": "ORD-MID-REJ",
            "status_code": "202",
            "gross_amount": gross_str,
            "transaction_status": "expire",
            "transaction_id": "tx-mid-rej-deny",
            "payment_type": "credit_card",
        },
    )
    assert exp_code == 200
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
    assert 'id="midtrans-snap-script"' in html
    assert "onerror=" not in html
    assert 'data-snap-token="snap-token-ui-test"' in html
    assert 'data-token-endpoint="/orders/ORD-MID-UI/midtrans/token"' in html
    assert 'data-detail-url="/orders/ORD-MID-UI"' in html
    assert 'data-auto-open="true"' in html
    assert "/static/script.js" in html

    js_resp = client.get("/static/script.js")
    assert js_resp.status_code == 200
    js = js_resp.get_data(as_text=True)
    assert "isSnapOpen" in js
    assert "resetButton()" in js
    assert "typeof window.snap === 'undefined'" in js
    assert "addEventListener('error', markSnapLoadFailed)" in js
    assert "Skrip Midtrans Snap gagal dimuat di browser" in js


def test_midtrans_csrf_enforced_for_token_and_polling_and_webhook_removed(midtrans_app):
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
        resp_poll_no_csrf = client.post("/orders/ORD-MID-CSRF/midtrans/status")
        assert resp_poll_no_csrf.status_code == 400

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
        poll_http = MagicMock()
        poll_http.status_code = 200
        poll_http.json.return_value = {
            "order_id": "ORD-MID-CSRF",
            "status_code": "200",
            "gross_amount": gross_str,
            "currency": "IDR",
            "transaction_status": "settlement",
            "transaction_id": "tx-mid-csrf-settle",
            "payment_type": "qris",
        }
        with patch.object(midtrans_service, "get_snap_redis_client", return_value=ThreadSafeFakeRedis()):
            with patch("app.utils.midtrans_service.requests.get", return_value=poll_http):
                resp_poll_csrf = client.post(
                    "/orders/ORD-MID-CSRF/midtrans/status",
                    headers={"X-CSRFToken": csrf_token},
                )
        assert resp_poll_csrf.status_code == 200
        assert resp_poll_csrf.get_json()["order_status"] == "Diproses"

        resp_removed_webhook = client.post("/payments/midtrans/notification", json={})
        assert resp_removed_webhook.status_code == 404
    finally:
        midtrans_app.config["WTF_CSRF_ENABLED"] = False


def test_midtrans_status_pending_cancellation_holds_order_status_and_stock(midtrans_app):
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

    gross_str = f"{int(total)}.00"
    code, msg = _apply_status(
        midtrans_app,
        {
            "order_id": "ORD-MID-HOLD",
            "status_code": "200",
            "gross_amount": gross_str,
            "transaction_status": "settlement",
            "transaction_id": "tx-mid-hold-settle",
            "payment_type": "bank_transfer",
        },
    )
    assert code == 200
    assert "menunggu peninjauan pembatalan admin" in msg.lower()

    with midtrans_app.app_context():
        order = db.session.get(Order, "ORD-MID-HOLD")
        payment = Payment.query.filter_by(order_id="ORD-MID-HOLD").first()
        prod = Product.query.first()
        assert order.status == "Menunggu Pembayaran"
        assert payment.status == "Disetujui"
        assert prod.stock == 8


def test_f01_late_capture_and_settlement_on_cancelled_order_mark_reconciliation_without_reactivating(
    midtrans_app,
):
    from datetime import date, datetime, timezone
    from app.routes.admin import _get_approved_report_data

    user_id, total = _seed_midtrans_order(midtrans_app, order_id="ORD-F01-RECON", qty=2)
    gross_str = f"{int(total)}.00"
    client = midtrans_app.test_client()
    _login(client, user_id)

    # Customer membatalkan pesanan dalam 15 menit -> Order Dibatalkan, stok kembali ke 10
    assert (
        client.post(
            "/orders/ORD-F01-RECON/cancel",
            data={"reason_category": "Berubah pikiran", "reason_detail": ""},
            follow_redirects=True,
        ).status_code
        == 200
    )

    # 1. Status capture(accept) datang terlambat -> Payment Perlu Rekonsiliasi, Order tetap Dibatalkan
    cap_code, _ = _apply_status(
        midtrans_app,
        {
            "order_id": "ORD-F01-RECON",
            "status_code": "200",
            "gross_amount": gross_str,
            "transaction_status": "capture",
            "fraud_status": "accept",
            "transaction_id": "tx-f01-recon-1",
            "payment_type": "credit_card",
        },
    )
    assert cap_code == 200

    with midtrans_app.app_context():
        order = db.session.get(Order, "ORD-F01-RECON")
        payment = Payment.query.filter_by(order_id="ORD-F01-RECON").first()
        assert order.status == "Dibatalkan"
        assert payment.status == "Perlu Rekonsiliasi"
        assert payment.midtrans_transaction_status == "capture"
        assert payment.midtrans_transaction_id == "tx-f01-recon-1"
        assert payment.midtrans_payment_type == "credit_card"
        assert payment.midtrans_fraud_status == "accept"
        assert payment.midtrans_notified_at is not None
        assert Product.query.first().stock == 10

    # 2. Settlement menyusul untuk tx yang sama -> metadata naik ke settlement, status tetap Perlu Rekonsiliasi
    settle_code, _ = _apply_status(
        midtrans_app,
        {
            "order_id": "ORD-F01-RECON",
            "status_code": "200",
            "gross_amount": gross_str,
            "transaction_status": "settlement",
            "transaction_id": "tx-f01-recon-1",
            "payment_type": "credit_card",
        },
    )
    assert settle_code == 200

    # 3. Duplikat settlement tidak memproses ulang stok atau mengaktifkan pesanan
    dup_code, _ = _apply_status(
        midtrans_app,
        {
            "order_id": "ORD-F01-RECON",
            "status_code": "200",
            "gross_amount": gross_str,
            "transaction_status": "settlement",
            "transaction_id": "tx-f01-recon-1",
            "payment_type": "credit_card",
        },
    )
    assert dup_code == 200

    with midtrans_app.app_context():
        order = db.session.get(Order, "ORD-F01-RECON")
        payment = Payment.query.filter_by(order_id="ORD-F01-RECON").first()
        assert order.status == "Dibatalkan"
        assert payment.status == "Perlu Rekonsiliasi"
        assert payment.midtrans_transaction_status == "settlement"
        assert Product.query.first().stock == 10

        today = datetime.now(timezone.utc).date()
        report_payments, report_revenue = _get_approved_report_data(today, today)
        assert all(p.id != payment.id for p in report_payments)
        assert report_revenue == Decimal("0")


def test_f01_monotonic_status_guards_and_verified_transaction_id_protection(midtrans_app):
    _, total = _seed_midtrans_order(midtrans_app, order_id="ORD-F01-MONO", qty=2)
    gross_str = f"{int(total)}.00"

    def _send(tx_status, tx_id="tx-f01-mono-1", fraud_status=None, status_code="200"):
        payload = {
            "order_id": "ORD-F01-MONO",
            "status_code": status_code,
            "gross_amount": gross_str,
            "transaction_status": tx_status,
            "transaction_id": tx_id,
            "payment_type": "credit_card",
        }
        if fraud_status is not None:
            payload["fraud_status"] = fraud_status
        code, _ = _apply_status(midtrans_app, payload)
        return code

    # capture(accept) -> Disetujui / Diproses
    assert _send("capture", fraud_status="accept") == 200
    with midtrans_app.app_context():
        p = Payment.query.filter_by(order_id="ORD-F01-MONO").first()
        assert p.status == "Disetujui"
        assert p.midtrans_transaction_status == "capture"
        assert db.session.get(Order, "ORD-F01-MONO").status == "Diproses"

    # capture -> settlement diperbolehkan secara monotonik
    assert _send("settlement") == 200
    with midtrans_app.app_context():
        p = Payment.query.filter_by(order_id="ORD-F01-MONO").first()
        assert p.status == "Disetujui"
        assert p.midtrans_transaction_status == "settlement"
        assert Product.query.first().stock == 8

    # settlement -> capture / pending / challenge / deny / expire / cancel TIDAK boleh menurunkan status
    for old_status, fraud, code in (
        ("capture", "accept", "200"),
        ("capture", "challenge", "200"),
        ("pending", None, "201"),
        ("deny", "deny", "202"),
        ("failure", None, "200"),
        ("expire", None, "202"),
        ("cancel", None, "200"),
    ):
        assert _send(old_status, fraud_status=fraud, status_code=code) == 200

    with midtrans_app.app_context():
        p = Payment.query.filter_by(order_id="ORD-F01-MONO").first()
        assert p.status == "Disetujui"
        assert p.midtrans_transaction_status == "settlement"
        assert p.midtrans_transaction_id == "tx-f01-mono-1"
        assert db.session.get(Order, "ORD-F01-MONO").status == "Diproses"
        assert Product.query.first().stock == 8

    # Transaksi dengan transaction_id berbeda tidak boleh menimpa metadata terverifikasi
    mismatch_code = _send("settlement", tx_id="tx-f01-foreign-999")
    assert mismatch_code == 400
    with midtrans_app.app_context():
        p = Payment.query.filter_by(order_id="ORD-F01-MONO").first()
        assert p.midtrans_transaction_id == "tx-f01-mono-1"
        assert p.midtrans_transaction_status == "settlement"


def test_f01_pending_cancel_admin_reject_and_approve_sync_with_stock_flag_consistency(
    midtrans_app,
):
    client = midtrans_app.test_client()
    with midtrans_app.app_context():
        admin_id = User.query.filter_by(email="admin.mid@example.com").first().id

    # A. pending_cancel + settlement -> Admin reject -> Order sinkron menjadi Diproses
    user_id, total_a = _seed_midtrans_order(midtrans_app, order_id="ORD-F01-REJ-SYNC", qty=2)
    with midtrans_app.app_context():
        req_a = OrderCancellationRequest(
            order_id="ORD-F01-REJ-SYNC",
            user_id=user_id,
            reason_category="Berubah pikiran",
            previous_order_status="Menunggu Pembayaran",
            status="Menunggu Persetujuan",
            stock_restored=False,
        )
        db.session.add(req_a)
        db.session.commit()
        req_a_id = req_a.id

    gross_a = f"{int(total_a)}.00"
    assert (
        _apply_status(
            midtrans_app,
            {
                "order_id": "ORD-F01-REJ-SYNC",
                "status_code": "200",
                "gross_amount": gross_a,
                "transaction_status": "settlement",
                "transaction_id": "tx-f01-rej-sync",
            },
        )[0]
        == 200
    )

    _login(client, admin_id, role="Admin")
    assert (
        client.post(
            "/admin/cancellations/action",
            data={
                "cancellation_id": str(req_a_id),
                "action": "reject",
                "reason": "Pembayaran sudah settlement",
            },
            follow_redirects=False,
        ).status_code
        == 302
    )

    with midtrans_app.app_context():
        assert db.session.get(Order, "ORD-F01-REJ-SYNC").status == "Diproses"
        assert Payment.query.filter_by(order_id="ORD-F01-REJ-SYNC").first().status == "Disetujui"
        assert db.session.get(OrderCancellationRequest, req_a_id).status == "Ditolak"
        assert Product.query.first().stock == 8

    # B. pending_cancel + settlement -> Admin approve -> Order Dibatalkan, Payment Perlu Rekonsiliasi, stok kembali
    _, total_b = _seed_midtrans_order(midtrans_app, order_id="ORD-F01-APP-RECON", qty=2)
    with midtrans_app.app_context():
        req_b = OrderCancellationRequest(
            order_id="ORD-F01-APP-RECON",
            user_id=user_id,
            reason_category="Salah memilih produk",
            previous_order_status="Menunggu Pembayaran",
            status="Menunggu Persetujuan",
            stock_restored=False,
        )
        db.session.add(req_b)
        db.session.commit()
        req_b_id = req_b.id

    gross_b = f"{int(total_b)}.00"
    assert (
        _apply_status(
            midtrans_app,
            {
                "order_id": "ORD-F01-APP-RECON",
                "status_code": "200",
                "gross_amount": gross_b,
                "transaction_status": "settlement",
                "transaction_id": "tx-f01-app-recon",
            },
        )[0]
        == 200
    )

    assert (
        client.post(
            "/admin/cancellations/action",
            data={
                "cancellation_id": str(req_b_id),
                "action": "approve",
                "reason": "Disetujui untuk rekonsiliasi refund",
            },
            follow_redirects=False,
        ).status_code
        == 302
    )

    with midtrans_app.app_context():
        assert db.session.get(Order, "ORD-F01-APP-RECON").status == "Dibatalkan"
        p_b = Payment.query.filter_by(order_id="ORD-F01-APP-RECON").first()
        assert p_b.status == "Perlu Rekonsiliasi"
        assert db.session.get(OrderCancellationRequest, req_b_id).stock_restored is True
        assert Product.query.first().stock == 8  # ORD-F01-REJ-SYNC (-2) + ORD-F01-APP-RECON (-2 +2)

    # C. Reject saat stok pernah dikembalikan (multiple OrderCancellationRequest + gateway flag) -> re-reserve & reset ALL flags
    _, total_c = _seed_midtrans_order(midtrans_app, order_id="ORD-F01-RESV-OK", qty=2)
    with midtrans_app.app_context():
        prod = Product.query.first()
        prod.stock += 2  # simulasikan stok sudah pernah dikembalikan (+2 -> 8)
        p_c = Payment.query.filter_by(order_id="ORD-F01-RESV-OK").first()
        p_c.status = "Disetujui"
        p_c.midtrans_transaction_status = "settlement"
        p_c.midtrans_transaction_id = "tx-f01-resv-ok"
        p_c.stock_restored_by_gateway = True
        hist_req = OrderCancellationRequest(
            order_id="ORD-F01-RESV-OK",
            user_id=user_id,
            reason_category="Berubah pikiran",
            previous_order_status="Menunggu Pembayaran",
            status="Ditolak",
            stock_restored=True,
        )
        curr_req = OrderCancellationRequest(
            order_id="ORD-F01-RESV-OK",
            user_id=user_id,
            reason_category="Lainnya",
            previous_order_status="Menunggu Pembayaran",
            status="Menunggu Persetujuan",
            stock_restored=True,
        )
        db.session.add_all([hist_req, curr_req])
        db.session.commit()
        hist_id, curr_id = hist_req.id, curr_req.id

    assert (
        client.post(
            "/admin/cancellations/action",
            data={
                "cancellation_id": str(curr_id),
                "action": "reject",
                "reason": "Stok mencukupi dan pembayaran sah",
            },
            follow_redirects=False,
        ).status_code
        == 302
    )

    with midtrans_app.app_context():
        assert db.session.get(Order, "ORD-F01-RESV-OK").status == "Diproses"
        p_c = Payment.query.filter_by(order_id="ORD-F01-RESV-OK").first()
        assert p_c.stock_restored_by_gateway is False
        assert db.session.get(OrderCancellationRequest, hist_id).stock_restored is False
        assert db.session.get(OrderCancellationRequest, curr_id).stock_restored is False
        assert Product.query.first().stock == 6

        # Pembatalan lanjutan tetap dapat mengembalikan stok tepat 1x (6 -> 8)
        from app.utils.cancellations import restore_order_stock_once

        later_req = OrderCancellationRequest(
            order_id="ORD-F01-RESV-OK",
            user_id=user_id,
            reason_category="Berubah pikiran",
            previous_order_status="Diproses",
            status="Disetujui",
            stock_restored=False,
        )
        db.session.add(later_req)
        order_c = db.session.get(Order, "ORD-F01-RESV-OK")
        assert restore_order_stock_once(order_c, later_req) is True
        db.session.commit()
        assert Product.query.first().stock == 8
        assert later_req.stock_restored is True

    # D. Reject saat stok pernah dikembalikan tetapi stok habis -> tidak memotong stok, Dibatalkan + Perlu Rekonsiliasi
    _, _ = _seed_midtrans_order(midtrans_app, order_id="ORD-F01-NOSTOCK", qty=3)
    with midtrans_app.app_context():
        prod = Product.query.first()
        prod.stock = 1  # Kurang dari qty=3
        p_d = Payment.query.filter_by(order_id="ORD-F01-NOSTOCK").first()
        p_d.status = "Disetujui"
        p_d.midtrans_transaction_status = "settlement"
        p_d.midtrans_transaction_id = "tx-f01-nostock"
        p_d.stock_restored_by_gateway = True
        req_d = OrderCancellationRequest(
            order_id="ORD-F01-NOSTOCK",
            user_id=user_id,
            reason_category="Berubah pikiran",
            previous_order_status="Menunggu Pembayaran",
            status="Menunggu Persetujuan",
            stock_restored=False,
        )
        db.session.add(req_d)
        db.session.commit()
        req_d_id = req_d.id

    assert (
        client.post(
            "/admin/cancellations/action",
            data={
                "cancellation_id": str(req_d_id),
                "action": "reject",
                "reason": "Coba aktifkan kembali",
            },
            follow_redirects=False,
        ).status_code
        == 302
    )

    with midtrans_app.app_context():
        assert db.session.get(Order, "ORD-F01-NOSTOCK").status == "Dibatalkan"
        p_d = Payment.query.filter_by(order_id="ORD-F01-NOSTOCK").first()
        assert p_d.status == "Perlu Rekonsiliasi"
        assert p_d.stock_restored_by_gateway is True
        assert Product.query.first().stock == 1

    # E. pending_cancel + Midtrans expire -> Admin reject -> Order disinkronkan Dibatalkan & stok kembali 1x
    with midtrans_app.app_context():
        Product.query.first().stock = 5
        db.session.commit()
    _, total_e = _seed_midtrans_order(midtrans_app, order_id="ORD-F01-EXP-REJ", qty=2)
    with midtrans_app.app_context():
        req_e = OrderCancellationRequest(
            order_id="ORD-F01-EXP-REJ",
            user_id=user_id,
            reason_category="Berubah pikiran",
            previous_order_status="Menunggu Pembayaran",
            status="Menunggu Persetujuan",
            stock_restored=False,
        )
        db.session.add(req_e)
        db.session.commit()
        req_e_id = req_e.id

    gross_e = f"{int(total_e)}.00"
    assert (
        _apply_status(
            midtrans_app,
            {
                "order_id": "ORD-F01-EXP-REJ",
                "status_code": "202",
                "gross_amount": gross_e,
                "transaction_status": "expire",
                "transaction_id": "tx-f01-exp-rej",
            },
        )[0]
        == 200
    )

    assert (
        client.post(
            "/admin/cancellations/action",
            data={
                "cancellation_id": str(req_e_id),
                "action": "reject",
                "reason": "Pembayaran sudah kedaluwarsa",
            },
            follow_redirects=False,
        ).status_code
        == 302
    )

    with midtrans_app.app_context():
        assert db.session.get(Order, "ORD-F01-EXP-REJ").status == "Dibatalkan"
        p_e = Payment.query.filter_by(order_id="ORD-F01-EXP-REJ").first()
        assert p_e.status == "Dibatalkan"
        assert p_e.stock_restored_by_gateway is True
        assert Product.query.first().stock == 5


def test_f01_admin_backend_and_ui_guards_for_reconciliation(midtrans_app):
    client = midtrans_app.test_client()
    user_id, _ = _seed_midtrans_order(midtrans_app, order_id="ORD-F01-UI", qty=1)

    with midtrans_app.app_context():
        admin_id = User.query.filter_by(email="admin.mid@example.com").first().id
        order = db.session.get(Order, "ORD-F01-UI")
        order.status = "Dibatalkan"
        payment = Payment.query.filter_by(order_id="ORD-F01-UI").first()
        payment.status = "Perlu Rekonsiliasi"
        payment.midtrans_transaction_status = "settlement"
        payment.midtrans_transaction_id = "tx-f01-ui-recon"
        payment.midtrans_payment_type = "qris"
        cancel_req = OrderCancellationRequest(
            order_id="ORD-F01-UI",
            user_id=user_id,
            reason_category="Berubah pikiran",
            previous_order_status="Menunggu Pembayaran",
            status="Disetujui",
            stock_restored=True,
        )
        db.session.add(cancel_req)
        db.session.commit()
        payment_id = payment.id

    _login(client, admin_id, role="Admin")

    # Backend guard harus menolak approve & reject manual pada Perlu Rekonsiliasi
    for act in ("approve", "reject"):
        resp = client.post(
            "/admin/payments/action",
            data={
                "payment_id": payment_id,
                "action": act,
                "reason": "Tidak boleh mengubah status rekonsiliasi",
            },
            follow_redirects=True,
        )
        assert resp.status_code == 200
        assert "perlu rekonsiliasi" in resp.get_data(as_text=True).lower()

    with midtrans_app.app_context():
        assert Payment.query.filter_by(id=payment_id).first().status == "Perlu Rekonsiliasi"
        assert db.session.get(Order, "ORD-F01-UI").status == "Dibatalkan"

    # Halaman admin payments & cancellations menampilkan status dan metadata Midtrans
    pay_page = client.get(f"/admin/payments?status=Perlu+Rekonsiliasi&inv={payment_id}")
    assert pay_page.status_code == 200
    pay_html = pay_page.get_data(as_text=True)
    assert "Perlu Rekonsiliasi" in pay_html
    assert "tx-f01-ui-recon" in pay_html
    assert "qris" in pay_html
    assert 'name="action" value="approve"' not in pay_html

    cancel_page = client.get("/admin/cancellations")
    assert cancel_page.status_code == 200
    cancel_html = cancel_page.get_data(as_text=True)
    assert "Perlu Rekonsiliasi" in cancel_html
    assert "tx-f01-ui-recon" in cancel_html


def test_f01_db_failure_rolls_back_status_sync_and_cancellation_atomically(midtrans_app):
    user_id, total = _seed_midtrans_order(midtrans_app, order_id="ORD-F01-RBK", qty=2)
    with midtrans_app.app_context():
        order = db.session.get(Order, "ORD-F01-RBK")
        order.status = "Dibatalkan"
        payment = Payment.query.filter_by(order_id="ORD-F01-RBK").first()
        payment.status = "Dibatalkan"
        db.session.commit()

    client = midtrans_app.test_client()
    gross_str = f"{int(total)}.00"
    with patch("app.utils.midtrans_service.db.session.commit", side_effect=RuntimeError("db down")):
        err_code, _ = _apply_status(
            midtrans_app,
            {
                "order_id": "ORD-F01-RBK",
                "status_code": "200",
                "gross_amount": gross_str,
                "transaction_status": "settlement",
                "transaction_id": "tx-f01-rollback",
            },
        )
    assert err_code == 500

    with midtrans_app.app_context():
        payment = Payment.query.filter_by(order_id="ORD-F01-RBK").first()
        assert payment.status == "Dibatalkan"
        assert payment.midtrans_transaction_id is None
        assert db.session.get(Order, "ORD-F01-RBK").status == "Dibatalkan"
        assert Product.query.first().stock == 8

    # Kegagalan DB pada process_cancellation_action harus melakukan rollback utuh
    with midtrans_app.app_context():
        admin_id = User.query.filter_by(email="admin.mid@example.com").first().id
        ord_2 = Order.query.filter_by(id="ORD-F01-RBK").first()
        ord_2.status = "Menunggu Pembayaran"
        pay_2 = Payment.query.filter_by(order_id="ORD-F01-RBK").first()
        pay_2.status = "Disetujui"
        pay_2.stock_restored_by_gateway = True
        cancel_2 = OrderCancellationRequest(
            order_id="ORD-F01-RBK",
            user_id=user_id,
            reason_category="Berubah pikiran",
            previous_order_status="Menunggu Pembayaran",
            status="Menunggu Persetujuan",
            stock_restored=True,
        )
        db.session.add(cancel_2)
        db.session.commit()
        cancel_2_id = cancel_2.id

    _login(client, admin_id, role="Admin")
    with patch("app.routes.admin.db.session.commit", side_effect=RuntimeError("db down on admin action")):
        admin_resp = client.post(
            "/admin/cancellations/action",
            data={
                "cancellation_id": str(cancel_2_id),
                "action": "reject",
                "reason": "Rollback uji admin",
            },
            follow_redirects=False,
        )
    assert admin_resp.status_code == 302

    with midtrans_app.app_context():
        assert db.session.get(Order, "ORD-F01-RBK").status == "Menunggu Pembayaran"
        p_after = Payment.query.filter_by(order_id="ORD-F01-RBK").first()
        assert p_after.status == "Disetujui"
        assert p_after.stock_restored_by_gateway is True
        c_after = db.session.get(OrderCancellationRequest, cancel_2_id)
        assert c_after.status == "Menunggu Persetujuan"
        assert c_after.stock_restored is True
        assert Product.query.first().stock == 8


def test_midtrans_snap_uses_server_key_and_webhook_route_removed(midtrans_app):
    """Snap Token API menggunakan MIDTRANS_SERVER_KEY dan route webhook mengembalikan 404."""
    _seed_midtrans_order(midtrans_app, order_id="ORD-SIG-SNAP", qty=1)
    with midtrans_app.app_context():
        cust_id = User.query.filter_by(email="midtrans.a@example.com").first().id
        pay_snap = Payment.query.filter_by(order_id="ORD-SIG-SNAP").first()
        pay_snap.snap_token = None
        pay_snap.snap_redirect_url = None
        db.session.commit()

    client = midtrans_app.test_client()
    assert client.post("/payments/midtrans/notification", json={}).status_code == 404

    _login(client, cust_id)
    fake_resp = MagicMock(status_code=201)
    fake_resp.json.return_value = {
        "token": "snap-tok-server-key",
        "redirect_url": "https://app.sandbox.midtrans.com/snap/v4/redirection/snap-tok-server-key",
    }
    midtrans_app.config["MIDTRANS_SNAP_REDIS_CLIENT"] = ThreadSafeFakeRedis()

    with patch("app.utils.midtrans_service.requests.post", return_value=fake_resp) as mock_post:
        tok_resp = client.post("/orders/ORD-SIG-SNAP/midtrans/token")
    assert tok_resp.status_code == 200
    assert mock_post.call_args.kwargs["auth"] == (TEST_SERVER_KEY, "")


def test_midtrans_snap_token_endpoint_enforces_rate_limit_json_429():
    """Endpoint /midtrans/token membatasi spam request dan mengembalikan JSON 429."""
    from app.app import register_error_handlers
    from app.utils.midtrans_service import ThreadSafeFakeRedis

    rl_app = Flask(
        __name__,
        template_folder=os.path.abspath(
            os.path.join(os.path.dirname(__file__), "../../app/templates")
        ),
    )
    rl_app.config.update(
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
        MIDTRANS_SNAP_REDIS_CLIENT=ThreadSafeFakeRedis(),
    )
    db.init_app(rl_app)
    csrf.init_app(rl_app)
    mail.init_app(rl_app)
    prev_enabled = limiter.enabled
    limiter.enabled = True
    limiter.init_app(rl_app)
    register_blueprints(rl_app)
    register_error_handlers(rl_app)

    try:
        with rl_app.app_context():
            db.create_all()
            cust = User(
                name="Customer RateLimit",
                email="ratelimit.cust@example.com",
                phone="081234567890",
                password_hash=generate_password_hash("Password123!"),
                role="Pelanggan",
                status="Aktif",
            )
            db.session.add(cust)
            db.session.flush()
            order = Order(
                id="ORD-RATE-LIMIT",
                user_id=cust.id,
                recipient_name="Customer RateLimit",
                recipient_phone="081234567890",
                shipping_address="Jl. Test",
                province="Kepulauan Riau",
                city="Batam",
                district="Batam Kota",
                postal_code="29461",
                shipping_fee=Decimal("35000.00"),
                total_amount=Decimal("2035000.00"),
                status="Menunggu Pembayaran",
            )
            pay = Payment(
                id="PAY-RATE-LIMIT",
                order_id="ORD-RATE-LIMIT",
                user_id=cust.id,
                amount_num=Decimal("2035000.00"),
                method="Midtrans Snap",
                status="Menunggu Pembayaran",
                snap_token="tok-existing-rl",
                snap_redirect_url="https://app.sandbox.midtrans.com/snap/v4/redirection/tok-existing-rl",
            )
            db.session.add_all([order, pay])
            db.session.commit()
            cust_id = cust.id

        client = rl_app.test_client()
        _login(client, cust_id)

        for _ in range(10):
            ok_resp = client.post("/orders/ORD-RATE-LIMIT/midtrans/token")
            assert ok_resp.status_code == 200
            assert ok_resp.get_json()["snap_token"] == "tok-existing-rl"

        blocked_resp = client.post("/orders/ORD-RATE-LIMIT/midtrans/token")
        assert blocked_resp.status_code == 429
        body = blocked_resp.get_json()
        assert body is not None
        assert "Terlalu banyak permintaan" in body["error"]
    finally:
        with rl_app.app_context():
            db.session.remove()
            db.drop_all()
        limiter.enabled = prev_enabled
