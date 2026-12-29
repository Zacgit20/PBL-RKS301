import logging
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
from werkzeug.security import generate_password_hash

os.environ.setdefault("FLASK_SECRET_KEY", "unit-test-secret-key-not-for-prod")
os.environ.setdefault("DB_PASSWORD", "unit-test-db-pass")
os.environ.setdefault("REDIS_PASSWORD", "unit-test-redis-pass")

from app.app import register_error_handlers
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
    apply_midtrans_notification,
    get_midtrans_status_api_url,
)

TEST_SERVER_KEY = "SB-Mid-server-UNITTEST-ONLY-KEY"
TEST_CLIENT_KEY = "SB-Mid-client-UNITTEST-ONLY-KEY"


def _mock_core_status_response(status_code=200, json_payload=None, raise_json_error=False):
    resp = MagicMock()
    resp.status_code = status_code
    if raise_json_error:
        resp.json.side_effect = ValueError("Invalid JSON")
    else:
        resp.json.return_value = json_payload if json_payload is not None else {}
    return resp


def _create_test_app(*, csrf_enabled=False, limiter_enabled=False, is_production=False, cooldown_seconds=5):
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
        WTF_CSRF_ENABLED=csrf_enabled,
        RATELIMIT_STORAGE_URI="memory://",
        MIDTRANS_ENABLED=True,
        MIDTRANS_IS_PRODUCTION=is_production,
        MIDTRANS_SERVER_KEY=TEST_SERVER_KEY,
        MIDTRANS_CLIENT_KEY=TEST_CLIENT_KEY,
        MIDTRANS_STATUS_POLL_COOLDOWN_SECONDS=cooldown_seconds,
    )

    db.init_app(test_app)
    csrf.init_app(test_app)
    mail.init_app(test_app)

    prev_limiter_enabled = limiter.enabled
    limiter.enabled = limiter_enabled
    limiter.init_app(test_app)
    register_blueprints(test_app)
    register_error_handlers(test_app)

    with test_app.app_context():
        db.create_all()
        cust_a = User(
            name="Customer Poll A",
            email="poll.a@example.com",
            phone="081234567801",
            password_hash=generate_password_hash("Password123!"),
            role="Pelanggan",
            status="Aktif",
        )
        cust_b = User(
            name="Customer Poll B",
            email="poll.b@example.com",
            phone="081234567802",
            password_hash=generate_password_hash("Password123!"),
            role="Pelanggan",
            status="Aktif",
        )
        product = Product(
            sku="ITC-POLL-01",
            name="Router Wi-Fi 6",
            category="Networking",
            price_num=Decimal("1000000.00"),
            stock=10,
            specs="AX3000",
            image="uploads/products/test.jpg",
            is_active=True,
        )
        db.session.add_all([cust_a, cust_b, product])
        db.session.commit()

    return test_app, prev_limiter_enabled


@pytest.fixture
def poll_app():
    test_app, prev_limiter_enabled = _create_test_app()
    fake_redis = ThreadSafeFakeRedis()
    with patch.object(midtrans_service, "get_snap_redis_client", return_value=fake_redis):
        yield test_app

    with test_app.app_context():
        db.session.remove()
        db.drop_all()
    limiter.enabled = prev_limiter_enabled


def _login(client, user_id, role="Pelanggan"):
    with client.session_transaction() as sess:
        sess["user_id"] = user_id
        sess["role"] = role


def _seed_order(
    app,
    order_id="ORD-POLL-1",
    email="poll.a@example.com",
    method="Midtrans Snap",
    order_status="Menunggu Pembayaran",
    payment_status="Menunggu Pembayaran",
    qty=2,
    midtrans_transaction_id=None,
    stock_restored_by_gateway=False,
):
    with app.app_context():
        user = User.query.filter_by(email=email).first()
        product = Product.query.first()
        product.stock -= qty
        total = product.price_num * qty + Decimal("35000.00")

        order = Order(
            id=order_id,
            user_id=user.id,
            total_amount=total,
            shipping_fee=Decimal("35000.00"),
            status=order_status,
            recipient_name=user.name,
            recipient_phone="081234567801",
            shipping_address="Jl. Ahmad Yani No. 1",
            province="Kepulauan Riau",
            city="Batam",
            district="Batam Kota",
            postal_code="29461",
        )
        item = OrderItem(
            order_id=order_id,
            product_id=product.id,
            quantity=qty,
            price_at_purchase=product.price_num,
        )
        payment = Payment(
            id=f"PAY-{order_id}",
            user_id=user.id,
            order_id=order_id,
            amount_num=total,
            method=method,
            status=payment_status,
            midtrans_transaction_id=midtrans_transaction_id,
            stock_restored_by_gateway=stock_restored_by_gateway,
        )
        db.session.add_all([order, item, payment])
        db.session.commit()
        return user.id, product.id, total


def _core_payload(order_id="ORD-POLL-1", total=Decimal("2035000.00"), **overrides):
    data = {
        "status_code": "200",
        "order_id": order_id,
        "transaction_id": "tx-poll-001",
        "transaction_status": "settlement",
        "payment_type": "qris",
        "fraud_status": "accept",
        "gross_amount": f"{total:.2f}",
        "currency": "IDR",
    }
    data.update(overrides)
    return data


def test_core_status_url_sandbox_and_production():
    assert (
        get_midtrans_status_api_url("ORD-123", is_production=False)
        == "https://api.sandbox.midtrans.com/v2/ORD-123/status"
    )
    assert (
        get_midtrans_status_api_url("ORD-123", is_production=True)
        == "https://api.midtrans.com/v2/ORD-123/status"
    )


@pytest.mark.parametrize(
    "tx_status,fraud_status,expected_order_status,expected_payment_status,expected_stock",
    [
        ("settlement", "accept", "Diproses", "Disetujui", 8),
        ("capture", "accept", "Diproses", "Disetujui", 8),
        ("capture", "challenge", "Menunggu Pembayaran", "Menunggu Approval", 8),
        ("pending", "accept", "Menunggu Pembayaran", "Menunggu Pembayaran", 8),
        ("deny", "deny", "Dibatalkan", "Ditolak", 10),
        ("failure", None, "Dibatalkan", "Ditolak", 10),
        ("cancel", None, "Dibatalkan", "Dibatalkan", 10),
        ("expire", None, "Dibatalkan", "Dibatalkan", 10),
    ],
)
def test_poll_status_mappings_via_core_api(
    poll_app,
    caplog,
    tx_status,
    fraud_status,
    expected_order_status,
    expected_payment_status,
    expected_stock,
):
    uid, prod_id, total = _seed_order(poll_app, order_id=f"ORD-MAP-{tx_status}-{fraud_status}")
    payload = _core_payload(
        order_id=f"ORD-MAP-{tx_status}-{fraud_status}",
        total=total,
        transaction_status=tx_status,
        fraud_status=fraud_status,
    )
    client = poll_app.test_client()
    _login(client, uid)

    with caplog.at_level(logging.INFO):
        with patch("app.utils.midtrans_service.requests.get") as mock_get:
            mock_get.return_value = _mock_core_status_response(200, payload)
            resp = client.post(f"/orders/ORD-MAP-{tx_status}-{fraud_status}/midtrans/status")

    assert resp.status_code == 200
    body = resp.get_json()
    assert body["status"] == "ok"
    assert body["order_status"] == expected_order_status
    assert body["payment_status"] == expected_payment_status

    called_url = mock_get.call_args[0][0]
    called_kwargs = mock_get.call_args[1]
    assert called_url == f"https://api.sandbox.midtrans.com/v2/ORD-MAP-{tx_status}-{fraud_status}/status"
    assert called_kwargs["timeout"] == 10
    assert called_kwargs["auth"] == (TEST_SERVER_KEY, "")
    assert called_kwargs["headers"]["Accept"] == "application/json"
    assert TEST_SERVER_KEY not in resp.get_data(as_text=True)
    assert TEST_SERVER_KEY not in caplog.text

    with poll_app.app_context():
        order = db.session.get(Order, f"ORD-MAP-{tx_status}-{fraud_status}")
        payment = Payment.query.filter_by(order_id=order.id).first()
        prod = db.session.get(Product, prod_id)
        assert order.status == expected_order_status
        assert payment.status == expected_payment_status
        assert payment.midtrans_transaction_id == "tx-poll-001"
        assert payment.midtrans_payment_type == "qris"
        assert prod.stock == expected_stock


def test_poll_404_at_midtrans_leaves_order_unchanged(poll_app):
    uid, prod_id, _ = _seed_order(poll_app, order_id="ORD-POLL-404")
    client = poll_app.test_client()
    _login(client, uid)

    with patch("app.utils.midtrans_service.requests.get") as mock_get:
        mock_get.return_value = _mock_core_status_response(
            404,
            {"status_code": "404", "status_message": "Transaction doesn't exist."},
        )
        resp = client.post("/orders/ORD-POLL-404/midtrans/status")

    assert resp.status_code == 200
    body = resp.get_json()
    assert body["status"] == "ok"
    assert body["outcome"] == "not_found_at_gateway"
    assert body["changed"] is False
    assert body["order_status"] == "Menunggu Pembayaran"

    with poll_app.app_context():
        order = db.session.get(Order, "ORD-POLL-404")
        prod = db.session.get(Product, prod_id)
        assert order.status == "Menunggu Pembayaran"
        assert prod.stock == 8


def test_poll_timeout_network_error_and_invalid_json(poll_app):
    uid, _, _ = _seed_order(poll_app, order_id="ORD-POLL-ERR1")
    _seed_order(poll_app, order_id="ORD-POLL-ERR2")
    _seed_order(poll_app, order_id="ORD-POLL-ERR3")
    client = poll_app.test_client()
    _login(client, uid)

    with patch("app.utils.midtrans_service.requests.get", side_effect=requests.Timeout("timed out")):
        r_timeout = client.post("/orders/ORD-POLL-ERR1/midtrans/status")
    assert r_timeout.status_code == 504
    assert r_timeout.get_json()["outcome"] == "timeout"

    with patch(
        "app.utils.midtrans_service.requests.get",
        side_effect=requests.RequestException("connection reset"),
    ):
        r_req_err = client.post("/orders/ORD-POLL-ERR2/midtrans/status")
    assert r_req_err.status_code == 502
    assert r_req_err.get_json()["outcome"] == "midtrans_error"

    with patch("app.utils.midtrans_service.requests.get") as mock_get:
        mock_get.return_value = _mock_core_status_response(200, raise_json_error=True)
        r_bad_json = client.post("/orders/ORD-POLL-ERR3/midtrans/status")
    assert r_bad_json.status_code == 502
    assert r_bad_json.get_json()["outcome"] == "midtrans_error"


def test_poll_redis_unavailable_fails_closed_with_503():
    test_app, prev_limiter_enabled = _create_test_app()
    try:
        uid, _, _ = _seed_order(test_app, order_id="ORD-POLL-NOREDIS")
        client = test_app.test_client()
        _login(client, uid)

        with patch.object(midtrans_service, "get_snap_redis_client", return_value=None):
            with patch("app.utils.midtrans_service.requests.get") as mock_get:
                resp = client.post("/orders/ORD-POLL-NOREDIS/midtrans/status")

        assert resp.status_code == 503
        assert resp.get_json()["outcome"] == "redis_unavailable"
        mock_get.assert_not_called()
    finally:
        with test_app.app_context():
            db.session.remove()
            db.drop_all()
        limiter.enabled = prev_limiter_enabled


def test_poll_rejects_order_id_currency_amount_and_transaction_id_mismatch(poll_app):
    uid, _, total = _seed_order(
        poll_app,
        order_id="ORD-POLL-MISMATCH",
        midtrans_transaction_id="tx-original-123",
    )
    client = poll_app.test_client()
    _login(client, uid)

    bad_cases = [
        (_core_payload(order_id="ORD-OTHER", total=total), "invalid_payload"),
        (_core_payload(order_id="ORD-POLL-MISMATCH", total=total, currency="USD"), "invalid_payload"),
        (_core_payload(order_id="ORD-POLL-MISMATCH", total=Decimal("100000.00")), "amount_mismatch"),
        (
            _core_payload(
                order_id="ORD-POLL-MISMATCH",
                total=total,
                transaction_id="tx-spoofed-999",
            ),
            "transaction_id_mismatch",
        ),
    ]

    for idx, (payload, expected_outcome) in enumerate(bad_cases):
        # Refresh fake redis cooldown by using a separate order id or clearing cooldown keys
        with patch.object(
            midtrans_service, "get_snap_redis_client", return_value=ThreadSafeFakeRedis()
        ):
            with patch("app.utils.midtrans_service.requests.get") as mock_get:
                mock_get.return_value = _mock_core_status_response(200, payload)
                resp = client.post("/orders/ORD-POLL-MISMATCH/midtrans/status")

        assert resp.status_code == 400, f"case {idx} failed: {resp.get_json()}"
        assert resp.get_json()["outcome"] == expected_outcome

    with poll_app.app_context():
        order = db.session.get(Order, "ORD-POLL-MISMATCH")
        payment = Payment.query.filter_by(order_id=order.id).first()
        assert order.status == "Menunggu Pembayaran"
        assert payment.status == "Menunggu Pembayaran"
        assert payment.midtrans_transaction_id == "tx-original-123"


def test_poll_late_settlement_on_cancelled_order_marks_reconciliation(poll_app):
    uid, prod_id, total = _seed_order(
        poll_app,
        order_id="ORD-POLL-LATE-CANCEL",
        order_status="Dibatalkan",
        payment_status="Dibatalkan",
        stock_restored_by_gateway=True,
    )
    with poll_app.app_context():
        prod = db.session.get(Product, prod_id)
        prod.stock += 2
        cancel_req = OrderCancellationRequest(
            order_id="ORD-POLL-LATE-CANCEL",
            user_id=uid,
            reason_category="Berubah pikiran",
            previous_order_status="Menunggu Pembayaran",
            status="Disetujui",
            stock_restored=True,
        )
        db.session.add(cancel_req)
        db.session.commit()

    client = poll_app.test_client()
    _login(client, uid)

    with patch("app.utils.midtrans_service.requests.get") as mock_get:
        mock_get.return_value = _mock_core_status_response(
            200, _core_payload(order_id="ORD-POLL-LATE-CANCEL", total=total)
        )
        resp = client.post("/orders/ORD-POLL-LATE-CANCEL/midtrans/status")

    assert resp.status_code == 200
    body = resp.get_json()
    assert body["outcome"] == "reconciliation_required"
    assert body["order_status"] == "Dibatalkan"
    assert body["payment_status"] == "Perlu Rekonsiliasi"

    with poll_app.app_context():
        order = db.session.get(Order, "ORD-POLL-LATE-CANCEL")
        payment = Payment.query.filter_by(order_id=order.id).first()
        prod = db.session.get(Product, prod_id)
        assert order.status == "Dibatalkan"
        assert payment.status == "Perlu Rekonsiliasi"
        assert prod.stock == 10


def test_poll_idempotent_repeated_and_monotonic_no_downgrade(poll_app):
    uid, prod_id, total = _seed_order(poll_app, order_id="ORD-POLL-IDEM")
    client = poll_app.test_client()
    _login(client, uid)

    # Poll 1: settlement -> Diproses / Disetujui
    with patch("app.utils.midtrans_service.requests.get") as mock_get:
        mock_get.return_value = _mock_core_status_response(
            200, _core_payload(order_id="ORD-POLL-IDEM", total=total, transaction_status="settlement")
        )
        r1 = client.post("/orders/ORD-POLL-IDEM/midtrans/status")
    assert r1.status_code == 200
    assert r1.get_json()["outcome"] == "updated"
    assert r1.get_json()["changed"] is True

    # Poll 2: settlement repeated (new cooldown window) -> idempotent
    with patch.object(midtrans_service, "get_snap_redis_client", return_value=ThreadSafeFakeRedis()):
        with patch("app.utils.midtrans_service.requests.get") as mock_get:
            mock_get.return_value = _mock_core_status_response(
                200, _core_payload(order_id="ORD-POLL-IDEM", total=total, transaction_status="settlement")
            )
            r2 = client.post("/orders/ORD-POLL-IDEM/midtrans/status")
    assert r2.status_code == 200
    assert r2.get_json()["outcome"] == "idempotent"
    assert r2.get_json()["changed"] is False

    # Poll 3: stale downgrade pending/expire ignored monotonically
    with patch.object(midtrans_service, "get_snap_redis_client", return_value=ThreadSafeFakeRedis()):
        with patch("app.utils.midtrans_service.requests.get") as mock_get:
            mock_get.return_value = _mock_core_status_response(
                200, _core_payload(order_id="ORD-POLL-IDEM", total=total, transaction_status="pending")
            )
            r3 = client.post("/orders/ORD-POLL-IDEM/midtrans/status")
    assert r3.status_code == 200
    assert r3.get_json()["outcome"] == "idempotent"
    assert r3.get_json()["order_status"] == "Diproses"
    assert r3.get_json()["payment_status"] == "Disetujui"

    with poll_app.app_context():
        assert db.session.get(Product, prod_id).stock == 8


def test_poll_expire_then_webhook_cancel_restores_stock_only_once(poll_app):
    uid, prod_id, total = _seed_order(poll_app, order_id="ORD-POLL-STOCK-ONCE")
    client = poll_app.test_client()
    _login(client, uid)

    with patch("app.utils.midtrans_service.requests.get") as mock_get:
        mock_get.return_value = _mock_core_status_response(
            200, _core_payload(order_id="ORD-POLL-STOCK-ONCE", total=total, transaction_status="expire")
        )
        r_poll = client.post("/orders/ORD-POLL-STOCK-ONCE/midtrans/status")
    assert r_poll.status_code == 200
    assert r_poll.get_json()["order_status"] == "Dibatalkan"

    with poll_app.app_context():
        assert db.session.get(Product, prod_id).stock == 10

        # Subsequent webhook notification with cancel/expire must NOT double-restore stock
        import hashlib
        gross_str = f"{total:.2f}"
        raw = f"ORD-POLL-STOCK-ONCE202{gross_str}{TEST_SERVER_KEY}"
        sig = hashlib.sha512(raw.encode("utf-8")).hexdigest()
        code, msg = apply_midtrans_notification(
            {
                "order_id": "ORD-POLL-STOCK-ONCE",
                "status_code": "202",
                "gross_amount": gross_str,
                "signature_key": sig,
                "transaction_status": "cancel",
                "transaction_id": "tx-poll-001",
                "payment_type": "qris",
            },
            TEST_SERVER_KEY,
        )
        assert code == 200
        assert db.session.get(Product, prod_id).stock == 10


def test_poll_auth_and_idor_protection(poll_app):
    _, _, _ = _seed_order(poll_app, order_id="ORD-POLL-OWNED-BY-A", email="poll.a@example.com")
    with poll_app.app_context():
        cust_b = User.query.filter_by(email="poll.b@example.com").first()
        cust_b_id = cust_b.id

    client = poll_app.test_client()
    with patch("app.utils.midtrans_service.requests.get") as mock_get:
        unauth_resp = client.post("/orders/ORD-POLL-OWNED-BY-A/midtrans/status")
    assert unauth_resp.status_code == 401
    mock_get.assert_not_called()

    _login(client, cust_b_id)
    with patch("app.utils.midtrans_service.requests.get") as mock_get:
        idor_resp = client.post("/orders/ORD-POLL-OWNED-BY-A/midtrans/status")
    assert idor_resp.status_code == 404
    mock_get.assert_not_called()


def test_poll_redis_cooldown_returns_429(poll_app):
    uid, _, total = _seed_order(poll_app, order_id="ORD-POLL-COOLDOWN")
    client = poll_app.test_client()
    _login(client, uid)

    with patch("app.utils.midtrans_service.requests.get") as mock_get:
        mock_get.return_value = _mock_core_status_response(
            200, _core_payload(order_id="ORD-POLL-COOLDOWN", total=total, transaction_status="pending")
        )
        first = client.post("/orders/ORD-POLL-COOLDOWN/midtrans/status")
        second = client.post("/orders/ORD-POLL-COOLDOWN/midtrans/status")

    assert first.status_code == 200
    assert second.status_code == 429
    assert second.get_json()["outcome"] == "cooldown"
    assert mock_get.call_count == 1


def test_poll_csrf_protection_rejects_missing_token():
    test_app, prev_limiter_enabled = _create_test_app(csrf_enabled=True, limiter_enabled=False)
    try:
        uid, _, total = _seed_order(test_app, order_id="ORD-POLL-CSRF")
        client = test_app.test_client()
        _login(client, uid)

        # Missing CSRF token -> 400
        with patch.object(midtrans_service, "get_snap_redis_client", return_value=ThreadSafeFakeRedis()):
            r_no_csrf = client.post("/orders/ORD-POLL-CSRF/midtrans/status")
        assert r_no_csrf.status_code == 400

        # Generate CSRF inside client session via order detail GET
        detail_resp = client.get("/orders/ORD-POLL-CSRF")
        assert detail_resp.status_code == 200
        html = detail_resp.get_data(as_text=True)
        import re
        match = re.search(r'name="csrf-token"\s+content="([^"]+)"', html)
        assert match is not None
        token = match.group(1)

        with patch.object(midtrans_service, "get_snap_redis_client", return_value=ThreadSafeFakeRedis()):
            with patch("app.utils.midtrans_service.requests.get") as mock_get:
                mock_get.return_value = _mock_core_status_response(
                    200, _core_payload(order_id="ORD-POLL-CSRF", total=total)
                )
                r_with_csrf = client.post(
                    "/orders/ORD-POLL-CSRF/midtrans/status",
                    headers={"X-CSRFToken": token},
                )
        assert r_with_csrf.status_code == 200
        assert r_with_csrf.get_json()["order_status"] == "Diproses"
    finally:
        with test_app.app_context():
            db.session.remove()
            db.drop_all()
        limiter.enabled = prev_limiter_enabled


def test_poll_rate_limit_returns_429_json():
    test_app, prev_limiter_enabled = _create_test_app(
        csrf_enabled=False,
        limiter_enabled=True,
        cooldown_seconds=0,
    )
    try:
        uid, _, total = _seed_order(test_app, order_id="ORD-POLL-RL")
        client = test_app.test_client()
        _login(client, uid)

        statuses = []
        last_resp = None
        for _ in range(13):
            with patch.object(midtrans_service, "get_snap_redis_client", return_value=ThreadSafeFakeRedis()):
                with patch("app.utils.midtrans_service.requests.get") as mock_get:
                    mock_get.return_value = _mock_core_status_response(
                        200, _core_payload(order_id="ORD-POLL-RL", total=total, transaction_status="pending")
                    )
                    last_resp = client.post("/orders/ORD-POLL-RL/midtrans/status")
                    statuses.append(last_resp.status_code)

        assert all(code == 200 for code in statuses[:12])
        assert statuses[12] == 429
        rl_json = last_resp.get_json()
        assert rl_json is not None
        assert rl_json["status"] == "error"
        assert rl_json["outcome"] == "rate_limited"
        assert "error" in rl_json
    finally:
        with test_app.app_context():
            db.session.remove()
            db.drop_all()
        limiter.enabled = prev_limiter_enabled


def test_order_detail_button_visibility_and_external_js(poll_app):
    uid, _, _ = _seed_order(
        poll_app,
        order_id="ORD-UI-WAIT",
        order_status="Menunggu Pembayaran",
        payment_status="Menunggu Pembayaran",
    )
    _seed_order(
        poll_app,
        order_id="ORD-UI-CHALLENGE",
        order_status="Menunggu Pembayaran",
        payment_status="Menunggu Approval",
    )
    _seed_order(
        poll_app,
        order_id="ORD-UI-DONE",
        order_status="Selesai",
        payment_status="Disetujui",
    )
    _seed_order(
        poll_app,
        order_id="ORD-UI-CANCELLED",
        order_status="Dibatalkan",
        payment_status="Dibatalkan",
    )
    _seed_order(
        poll_app,
        order_id="ORD-UI-MANUAL",
        method="Transfer Bank Manual",
        order_status="Menunggu Pembayaran",
        payment_status="Menunggu Pembayaran",
    )

    client = poll_app.test_client()
    _login(client, uid)

    html_wait = client.get("/orders/ORD-UI-WAIT").get_data(as_text=True)
    assert 'id="midtrans-status-btn"' in html_wait
    assert 'id="midtrans-snap-script"' in html_wait
    assert 'data-token-endpoint="/orders/ORD-UI-WAIT/midtrans/token"' in html_wait
    assert 'data-status-endpoint="/orders/ORD-UI-WAIT/midtrans/status"' in html_wait
    assert "Periksa Status Pembayaran" in html_wait
    assert "onerror=" not in html_wait
    assert "__itcornerSyncMidtransStatus" not in html_wait

    html_challenge = client.get("/orders/ORD-UI-CHALLENGE").get_data(as_text=True)
    assert 'id="midtrans-status-btn"' in html_challenge
    assert 'data-status-endpoint="/orders/ORD-UI-CHALLENGE/midtrans/status"' in html_challenge

    html_done = client.get("/orders/ORD-UI-DONE").get_data(as_text=True)
    assert 'id="midtrans-status-btn"' not in html_done

    html_cancelled = client.get("/orders/ORD-UI-CANCELLED").get_data(as_text=True)
    assert 'id="midtrans-status-btn"' not in html_cancelled

    html_manual = client.get("/orders/ORD-UI-MANUAL").get_data(as_text=True)
    assert 'id="midtrans-status-btn"' not in html_manual

    script_resp = client.get("/static/script.js")
    assert script_resp.status_code == 200
    script_text = script_resp.get_data(as_text=True)
    assert "initMidtransStatusPolling" in script_text
    assert "initMidtransSnap" in script_text
    assert "__itcornerSyncMidtransStatus" in script_text
    assert "window.__itcornerSyncMidtransStatus({ redirectAfter: true })" in script_text
