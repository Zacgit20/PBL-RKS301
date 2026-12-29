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
from sqlalchemy.orm import Query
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
from app.utils.midtrans_service import (
    SnapLockUnavailableError,
    ThreadSafeFakeRedis,
    _acquire_snap_inflight_lock,
    _apply_midtrans_status_locked,
    _release_snap_inflight_lock,
    _renew_snap_inflight_lock,
    get_snap_inflight_lock_key,
    get_snap_redis_client,
    save_snap_token_locked,
)

TEST_SERVER_KEY = "SB-Mid-server-UNITTEST-ONLY-KEY"
TEST_CLIENT_KEY = "SB-Mid-client-UNITTEST-ONLY-KEY"


def _mock_snap_ok(token="snap-tok-ok", redirect_url=None):
    resp = MagicMock()
    resp.status_code = 201
    resp.json.return_value = {
        "token": token,
        "redirect_url": redirect_url or f"https://app.sandbox.midtrans.com/snap/v4/redirection/{token}",
    }
    return resp


@pytest.fixture
def nv01_app():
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
        cust = User(
            name="Customer NV01",
            email="nv01.cust@example.com",
            phone="081234567890",
            password_hash=generate_password_hash("Password123!"),
            role="Pelanggan",
            status="Aktif",
        )
        admin = User(
            name="Admin NV01",
            email="nv01.admin@example.com",
            phone="081234567899",
            password_hash=generate_password_hash("AdminPass123!"),
            role="Admin",
            status="Aktif",
        )
        product = Product(
            sku="ITC-NV01",
            name="SSD NVMe NV01",
            category="Aksesori",
            price_num=Decimal("1000000.00"),
            stock=10,
            specs="1TB",
            image="uploads/products/test.jpg",
            is_active=True,
        )
        db.session.add_all([cust, admin, product])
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


def _seed_order(app, order_id="ORD-NV01-1", snap_token=None, qty=2):
    with app.app_context():
        cust = User.query.filter_by(email="nv01.cust@example.com").first()
        prod = Product.query.first()
        prod.stock -= qty
        total = prod.price_num * qty + Decimal("35000.00")
        order = Order(
            id=order_id,
            user_id=cust.id,
            total_amount=total,
            shipping_fee=Decimal("35000.00"),
            status="Menunggu Pembayaran",
            recipient_name=cust.name,
            recipient_phone=cust.phone,
            shipping_address="Jl. Batam No. 1",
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
                product_id=prod.id,
                quantity=qty,
                price_at_purchase=prod.price_num,
            )
        )
        db.session.add(
            Payment(
                id=f"PAY-{order.id}",
                user_id=cust.id,
                order_id=order.id,
                amount_num=total,
                method="Midtrans Snap",
                status="Menunggu Pembayaran",
                snap_token=snap_token,
            )
        )
        db.session.commit()
        return cust.id, total


def test_nv01_normal_creation_releases_read_tx_before_http_and_locks_canonical_order(nv01_app):
    cust_id, _ = _seed_order(nv01_app, order_id="ORD-NV01-NORM", snap_token=None)
    client = nv01_app.test_client()
    _login(client, cust_id)

    captured_locks = []
    pre_http_locks = []
    in_tx_before_http = []
    orig_with_for_update = Query.with_for_update

    def spy_with_for_update(self, *args, **kwargs):
        for desc in self.column_descriptions:
            entity = desc.get("entity")
            if entity is not None and hasattr(entity, "__tablename__"):
                captured_locks.append(entity.__tablename__)
        return orig_with_for_update(self, *args, **kwargs)

    def _fake_post(*args, **kwargs):
        pre_http_locks.extend(list(captured_locks))
        in_tx_before_http.append(db.session().in_transaction())
        return _mock_snap_ok("snap-norm-1")

    with (
        patch.object(Query, "with_for_update", autospec=True, side_effect=spy_with_for_update),
        patch("app.utils.midtrans_service.requests.post", side_effect=_fake_post),
    ):
        resp = client.post("/orders/ORD-NV01-NORM/midtrans/token")

    assert resp.status_code == 200
    assert resp.get_json()["snap_token"] == "snap-norm-1"
    assert pre_http_locks == []
    assert in_tx_before_http == [False]
    assert captured_locks == [
        "orders",
        "payments",
        "order_cancellation_requests",
    ]


def test_nv01_concurrent_token_saves_preserve_first_token_and_avoid_duplicates(nv01_app):
    cust_id, _ = _seed_order(nv01_app, order_id="ORD-NV01-RACE", snap_token=None)
    client = nv01_app.test_client()
    _login(client, cust_id)

    def _interleave_first_writer(*args, **kwargs):
        # Simulasikan request pertama menang lebih dulu saat HTTP request kedua berlangsung
        with nv01_app.app_context():
            res = save_snap_token_locked(
                order_id="ORD-NV01-RACE",
                user_id=cust_id,
                snap_token="snap-first-winner",
                snap_redirect_url="https://app.sandbox.midtrans.com/snap/v4/redirection/snap-first-winner",
            )
            assert res[0] == "saved"
        return _mock_snap_ok("snap-second-loser")

    with patch("app.utils.midtrans_service.requests.post", side_effect=_interleave_first_writer):
        resp = client.post("/orders/ORD-NV01-RACE/midtrans/token")

    assert resp.status_code == 200
    data = resp.get_json()
    assert data["snap_token"] == "snap-first-winner"

    with nv01_app.app_context():
        assert Order.query.filter_by(id="ORD-NV01-RACE").count() == 1
        assert Payment.query.filter_by(order_id="ORD-NV01-RACE").count() == 1
        payment = Payment.query.filter_by(order_id="ORD-NV01-RACE").first()
        assert payment.snap_token == "snap-first-winner"


def test_nv01_cancel_during_http_discards_orphan_token_without_reactivating(nv01_app, caplog):
    cust_id, _ = _seed_order(nv01_app, order_id="ORD-NV01-CANC", snap_token=None, qty=2)
    client = nv01_app.test_client()
    _login(client, cust_id)

    other_client = nv01_app.test_client()
    _login(other_client, cust_id)

    def _cancel_while_calling_midtrans(*args, **kwargs):
        r = other_client.post(
            "/orders/ORD-NV01-CANC/cancel",
            data={"reason_category": "Berubah pikiran", "reason_detail": ""},
            follow_redirects=False,
        )
        assert r.status_code == 302
        return _mock_snap_ok("snap-orphan-cancel-secret-tok")

    caplog.set_level(logging.WARNING)
    with patch("app.utils.midtrans_service.requests.post", side_effect=_cancel_while_calling_midtrans):
        resp = client.post("/orders/ORD-NV01-CANC/midtrans/token")

    assert resp.status_code == 409
    assert "dibatalkan" in resp.get_json()["error"].lower()
    assert "MIDTRANS ORPHAN SNAP TOKEN DISCARDED" in caplog.text
    assert "snap-orphan-cancel-secret-tok" not in caplog.text
    assert TEST_SERVER_KEY not in caplog.text

    with nv01_app.app_context():
        order = db.session.get(Order, "ORD-NV01-CANC")
        payment = Payment.query.filter_by(order_id="ORD-NV01-CANC").first()
        assert order.status == "Dibatalkan"
        assert payment.status == "Dibatalkan"
        assert payment.snap_token is None
        assert Product.query.first().stock == 10


def test_nv01_status_settlement_during_http_discards_token_and_keeps_approved(nv01_app):
    cust_id, total = _seed_order(nv01_app, order_id="ORD-NV01-SETT", snap_token=None, qty=2)
    gross = f"{int(total)}.00"
    client = nv01_app.test_client()
    _login(client, cust_id)

    def _settle_while_calling_midtrans(*args, **kwargs):
        with nv01_app.app_context():
            code, _, _, _, _ = _apply_midtrans_status_locked(
                expected_order_id="ORD-NV01-SETT",
                payload={
                    "order_id": "ORD-NV01-SETT",
                    "status_code": "200",
                    "gross_amount": gross,
                    "currency": "IDR",
                    "transaction_status": "settlement",
                    "transaction_id": "tx-nv01-sett",
                    "payment_type": "bank_transfer",
                },
                require_currency=True,
                strict_transaction_id=True,
                log_prefix="MIDTRANS POLL",
            )
            assert code == 200
        return _mock_snap_ok("snap-orphan-settle")

    with patch("app.utils.midtrans_service.requests.post", side_effect=_settle_while_calling_midtrans):
        resp = client.post("/orders/ORD-NV01-SETT/midtrans/token")

    assert resp.status_code == 409
    with nv01_app.app_context():
        order = db.session.get(Order, "ORD-NV01-SETT")
        payment = Payment.query.filter_by(order_id="ORD-NV01-SETT").first()
        assert order.status == "Diproses"
        assert payment.status == "Disetujui"
        assert payment.midtrans_transaction_id == "tx-nv01-sett"
        assert payment.snap_token is None
        assert Product.query.first().stock == 8


def test_nv01_status_expire_during_http_discards_token_and_restores_stock(nv01_app):
    cust_id, total = _seed_order(nv01_app, order_id="ORD-NV01-EXP", snap_token=None, qty=2)
    gross = f"{int(total)}.00"
    client = nv01_app.test_client()
    _login(client, cust_id)

    def _expire_while_calling_midtrans(*args, **kwargs):
        with nv01_app.app_context():
            code, _, _, _, _ = _apply_midtrans_status_locked(
                expected_order_id="ORD-NV01-EXP",
                payload={
                    "order_id": "ORD-NV01-EXP",
                    "status_code": "202",
                    "gross_amount": gross,
                    "currency": "IDR",
                    "transaction_status": "expire",
                    "transaction_id": "tx-nv01-exp",
                },
                require_currency=True,
                strict_transaction_id=True,
                log_prefix="MIDTRANS POLL",
            )
            assert code == 200
        return _mock_snap_ok("snap-orphan-exp")

    with patch("app.utils.midtrans_service.requests.post", side_effect=_expire_while_calling_midtrans):
        resp = client.post("/orders/ORD-NV01-EXP/midtrans/token")

    assert resp.status_code == 409
    with nv01_app.app_context():
        order = db.session.get(Order, "ORD-NV01-EXP")
        payment = Payment.query.filter_by(order_id="ORD-NV01-EXP").first()
        assert order.status == "Dibatalkan"
        assert payment.status == "Dibatalkan"
        assert payment.snap_token is None
        assert payment.stock_restored_by_gateway is True
        assert Product.query.first().stock == 10


def test_nv01_pending_cancel_and_checkout_conflict_do_not_overwrite_or_duplicate_order(nv01_app):
    cust_id, _ = _seed_order(nv01_app, order_id="ORD-NV01-PC", snap_token=None, qty=1)
    client = nv01_app.test_client()
    _login(client, cust_id)

    def _pending_cancel_during_http(*args, **kwargs):
        with nv01_app.app_context():
            req = OrderCancellationRequest(
                order_id="ORD-NV01-PC",
                user_id=cust_id,
                reason_category="Berubah pikiran",
                previous_order_status="Menunggu Pembayaran",
                status="Menunggu Persetujuan",
                stock_restored=False,
            )
            db.session.add(req)
            db.session.commit()
        return _mock_snap_ok("snap-orphan-pc")

    with patch("app.utils.midtrans_service.requests.post", side_effect=_pending_cancel_during_http):
        resp = client.post("/orders/ORD-NV01-PC/midtrans/token")

    assert resp.status_code == 409
    with nv01_app.app_context():
        assert Payment.query.filter_by(order_id="ORD-NV01-PC").first().snap_token is None

    # Uji checkout() saat status berubah sebelum save_snap_token_locked()
    with nv01_app.app_context():
        prod_id = Product.query.first().id
    with client.session_transaction() as sess:
        sess["cart"] = [{"product_id": prod_id, "quantity": 1}]

    def _settle_new_order_during_checkout_http(*args, **kwargs):
        payload = kwargs.get("json", {})
        oid = payload["transaction_details"]["order_id"]
        gross = f"{payload['transaction_details']['gross_amount']}.00"
        with nv01_app.app_context():
            code, _, _, _, _ = _apply_midtrans_status_locked(
                expected_order_id=oid,
                payload={
                    "order_id": oid,
                    "status_code": "200",
                    "gross_amount": gross,
                    "currency": "IDR",
                    "transaction_status": "settlement",
                    "transaction_id": f"tx-{oid}",
                },
                require_currency=True,
                strict_transaction_id=True,
                log_prefix="MIDTRANS POLL",
            )
            assert code == 200
        return _mock_snap_ok("snap-checkout-orphan")

    with patch("app.utils.midtrans_service.requests.post", side_effect=_settle_new_order_during_checkout_http):
        chk_resp = client.post(
            "/checkout",
            data={
                "nama_penerima": "Customer NV01",
                "telepon": "081234567890",
                "alamat_lengkap": "Jl. Batam No. 1",
                "provinsi": "Kepulauan Riau",
                "kota": "Batam",
                "kecamatan": "Batam Kota",
                "kode_pos": "29444",
                "metode_pembayaran": "Midtrans Snap",
            },
            follow_redirects=False,
        )

    assert chk_resp.status_code == 302
    assert "pay=1" not in chk_resp.headers["Location"]
    new_oid = chk_resp.headers["Location"].rstrip("/").split("/")[-1]
    with nv01_app.app_context():
        assert Order.query.filter_by(id=new_oid).count() == 1
        assert db.session.get(Order, new_oid).status == "Diproses"
        p_new = Payment.query.filter_by(order_id=new_oid).first()
        assert p_new.status == "Disetujui"
        assert p_new.snap_token is None


def test_nv01_timeout_invalid_response_and_safe_retry_without_new_order(nv01_app):
    cust_id, _ = _seed_order(nv01_app, order_id="ORD-NV01-ERR", snap_token=None, qty=1)
    client = nv01_app.test_client()
    _login(client, cust_id)

    invalid_resp = MagicMock()
    invalid_resp.status_code = 201
    invalid_resp.json.side_effect = ValueError("not json")

    with patch("app.utils.midtrans_service.requests.post", side_effect=requests.Timeout("slow")):
        r_tout = client.post("/orders/ORD-NV01-ERR/midtrans/token")
    assert r_tout.status_code == 502
    assert "coba kembali" in r_tout.get_json()["error"].lower()
    assert TEST_SERVER_KEY not in r_tout.get_data(as_text=True)

    with patch("app.utils.midtrans_service.requests.post", return_value=invalid_resp):
        r_bad = client.post("/orders/ORD-NV01-ERR/midtrans/token")
    assert r_bad.status_code == 502

    with nv01_app.app_context():
        assert db.session.get(Order, "ORD-NV01-ERR").status == "Menunggu Pembayaran"
        assert Payment.query.filter_by(order_id="ORD-NV01-ERR").first().status == "Menunggu Pembayaran"

    # Retry berikutnya pada order yang sama tetap berhasil tanpa order ganda
    with patch("app.utils.midtrans_service.requests.post", return_value=_mock_snap_ok("snap-retry-ok")):
        r_ok = client.post("/orders/ORD-NV01-ERR/midtrans/token")
    assert r_ok.status_code == 200
    assert r_ok.get_json()["snap_token"] == "snap-retry-ok"

    # Request berikut mempertahankan token valid yang sudah tersimpan tanpa hapus/timpa
    with patch("app.utils.midtrans_service.requests.post") as no_http:
        r_again = client.post("/orders/ORD-NV01-ERR/midtrans/token")
        no_http.assert_not_called()
    assert r_again.status_code == 200
    assert r_again.get_json()["snap_token"] == "snap-retry-ok"

    with nv01_app.app_context():
        assert Order.query.count() == 1
        assert Payment.query.count() == 1


def test_nv01_db_commit_failure_rolls_back_and_admin_views_remain_operational(nv01_app):
    cust_id, _ = _seed_order(nv01_app, order_id="ORD-NV01-DBERR", snap_token=None, qty=1)
    client = nv01_app.test_client()
    _login(client, cust_id)

    with (
        patch("app.utils.midtrans_service.requests.post", return_value=_mock_snap_ok("snap-db-fail")),
        patch("app.utils.midtrans_service.db.session.commit", side_effect=RuntimeError("db down")),
        patch("app.utils.midtrans_service.db.session.rollback", wraps=db.session.rollback) as spy_rb,
    ):
        resp = client.post("/orders/ORD-NV01-DBERR/midtrans/token")

    assert resp.status_code == 500
    assert spy_rb.call_count >= 1
    with nv01_app.app_context():
        assert Payment.query.filter_by(order_id="ORD-NV01-DBERR").first().snap_token is None

    # Pastikan halaman admin payments & orders tetap berfungsi normal
    with nv01_app.app_context():
        admin_id = User.query.filter_by(email="nv01.admin@example.com").first().id
    adm_client = nv01_app.test_client()
    _login(adm_client, admin_id, role="Admin")
    assert adm_client.get("/admin/payments?status=all").status_code == 200
    assert adm_client.get("/admin/orders?status=all").status_code == 200


def test_nv01_redis_singleflight_parallel_requests_send_only_one_midtrans_http(tmp_path):
    """Dua request paralel memakai Redis single-flight hanya mengirim 1 HTTP request ke Midtrans."""
    import threading
    from concurrent.futures import ThreadPoolExecutor

    db_file = tmp_path / "nv01_sf.db"
    sf_app = Flask(
        __name__,
        template_folder=os.path.abspath(
            os.path.join(os.path.dirname(__file__), "../../app/templates")
        ),
        static_folder=os.path.abspath(
            os.path.join(os.path.dirname(__file__), "../../app/static")
        ),
    )
    fake_redis = ThreadSafeFakeRedis()
    sf_app.config.update(
        TESTING=True,
        SECRET_KEY="unit-test-sf-secret",
        SQLALCHEMY_DATABASE_URI=f"sqlite:///{db_file}",
        SQLALCHEMY_ENGINE_OPTIONS={"connect_args": {"check_same_thread": False}},
        SQLALCHEMY_TRACK_MODIFICATIONS=False,
        WTF_CSRF_ENABLED=False,
        RATELIMIT_STORAGE_URI="memory://",
        MIDTRANS_ENABLED=True,
        MIDTRANS_IS_PRODUCTION=False,
        MIDTRANS_SERVER_KEY=TEST_SERVER_KEY,
        MIDTRANS_CLIENT_KEY=TEST_CLIENT_KEY,
        MIDTRANS_SNAP_REDIS_CLIENT=fake_redis,
        MIDTRANS_SNAP_LOCK_TTL=10,
        MIDTRANS_SNAP_LOCK_WAIT_SECONDS=5.0,
        MIDTRANS_SNAP_LOCK_POLL_INTERVAL=0.05,
    )
    db.init_app(sf_app)
    csrf.init_app(sf_app)
    mail.init_app(sf_app)
    prev_enabled = limiter.enabled
    limiter.enabled = False
    register_blueprints(sf_app)

    try:
        with sf_app.app_context():
            db.create_all()
            cust = User(
                name="SF Customer",
                email="nv01.cust@example.com",
                phone="081234567890",
                password_hash=generate_password_hash("Password123!"),
                role="Pelanggan",
                status="Aktif",
            )
            prod = Product(
                sku="ITC-SF-1",
                name="SSD SF",
                category="Aksesori",
                price_num=Decimal("1000000.00"),
                stock=10,
                specs="1TB",
                image="uploads/products/test.jpg",
                is_active=True,
            )
            db.session.add_all([cust, prod])
            db.session.commit()

        cust_id, _ = _seed_order(sf_app, order_id="ORD-NV01-SF1", snap_token=None, qty=1)
        entered_http = threading.Event()
        lock_key = get_snap_inflight_lock_key("ORD-NV01-SF1")

        def _slow_midtrans(*args, **kwargs):
            entered_http.set()
            import time
            time.sleep(0.25)
            return _mock_snap_ok("snap-singleflight-winner")

        with patch("app.utils.midtrans_service.requests.post", side_effect=_slow_midtrans) as mock_post:
            with ThreadPoolExecutor(max_workers=2) as pool:
                def _call_first():
                    c = sf_app.test_client()
                    _login(c, cust_id)
                    return c.post("/orders/ORD-NV01-SF1/midtrans/token")

                def _call_second():
                    assert entered_http.wait(5)
                    c = sf_app.test_client()
                    _login(c, cust_id)
                    return c.post("/orders/ORD-NV01-SF1/midtrans/token")

                f1 = pool.submit(_call_first)
                f2 = pool.submit(_call_second)
                r1, r2 = f1.result(10), f2.result(10)

        assert mock_post.call_count == 1
        assert r1.status_code == 200 and r2.status_code == 200
        assert r1.get_json()["snap_token"] == "snap-singleflight-winner"
        assert r2.get_json()["snap_token"] == "snap-singleflight-winner"
        assert fake_redis.get(lock_key) is None
    finally:
        with sf_app.app_context():
            db.session.remove()
            db.drop_all()
            db.engine.dispose()
        limiter.enabled = prev_enabled


def test_nv01_redis_second_request_times_out_when_lock_still_active(nv01_app):
    fake_redis = ThreadSafeFakeRedis()
    nv01_app.config["MIDTRANS_SNAP_REDIS_CLIENT"] = fake_redis
    nv01_app.config["MIDTRANS_SNAP_LOCK_WAIT_SECONDS"] = 0.12
    nv01_app.config["MIDTRANS_SNAP_LOCK_POLL_INTERVAL"] = 0.03

    cust_id, _ = _seed_order(nv01_app, order_id="ORD-NV01-BUSY", snap_token=None, qty=1)
    lock_key = get_snap_inflight_lock_key("ORD-NV01-BUSY")
    assert fake_redis.set(lock_key, "holder-worker-owner", nx=True, ex=25)

    client = nv01_app.test_client()
    _login(client, cust_id)
    with patch("app.utils.midtrans_service.requests.post") as mock_post:
        resp = client.post("/orders/ORD-NV01-BUSY/midtrans/token")

    mock_post.assert_not_called()
    assert resp.status_code == 409
    assert "sedang disiapkan" in resp.get_json()["error"].lower()
    assert fake_redis.get(lock_key) == "holder-worker-owner"


def test_nv01_redis_down_fails_closed_without_outbound_http(nv01_app, caplog):
    import logging
    from redis.exceptions import ConnectionError as RedisConnectionError

    class _BrokenRedis:
        def set(self, *args, **kwargs):
            raise RedisConnectionError("redis down")

        def eval(self, *args, **kwargs):
            raise RedisConnectionError("redis down")

    nv01_app.config["MIDTRANS_SNAP_REDIS_CLIENT"] = _BrokenRedis()
    cust_id, _ = _seed_order(nv01_app, order_id="ORD-NV01-RDOWN", snap_token=None, qty=1)
    client = nv01_app.test_client()
    _login(client, cust_id)

    caplog.set_level(logging.WARNING)
    with patch("app.utils.midtrans_service.requests.post") as mock_post:
        resp = client.post("/orders/ORD-NV01-RDOWN/midtrans/token")

    mock_post.assert_not_called()
    assert resp.status_code == 503
    assert "coba kembali" in resp.get_json()["error"].lower()
    assert "MIDTRANS SNAP REDIS" in caplog.text
    assert TEST_SERVER_KEY not in caplog.text

    with nv01_app.app_context():
        assert db.session.get(Order, "ORD-NV01-RDOWN").status == "Menunggu Pembayaran"
        p = Payment.query.filter_by(order_id="ORD-NV01-RDOWN").first()
        assert p.status == "Menunggu Pembayaran" and p.snap_token is None

    # Mode non-TESTING tanpa URI Redis tidak boleh jatuh ke fallback in-memory (harus fail-closed)
    nv01_app.config["MIDTRANS_SNAP_REDIS_CLIENT"] = None
    nv01_app.config["TESTING"] = False
    nv01_app.config["RATELIMIT_STORAGE_URI"] = "memory://"
    with nv01_app.app_context():
        with pytest.raises(SnapLockUnavailableError):
            get_snap_redis_client(nv01_app)


def test_nv01_lua_safe_release_ttl_expiry_and_lost_lease_protection(nv01_app, caplog):
    import time

    fake_redis = ThreadSafeFakeRedis()
    nv01_app.config["MIDTRANS_SNAP_REDIS_CLIENT"] = fake_redis
    cust_id, _ = _seed_order(nv01_app, order_id="ORD-NV01-LUA", snap_token=None, qty=1)
    lock_key = get_snap_inflight_lock_key("ORD-NV01-LUA")

    # Worker lama tidak bisa menghapus atau memperpanjang lock milik worker baru
    assert _acquire_snap_inflight_lock(fake_redis, lock_key, "worker-new-owner", 15) is True
    assert _renew_snap_inflight_lock(fake_redis, lock_key, "worker-old-owner", 15) is False
    assert _release_snap_inflight_lock(fake_redis, lock_key, "worker-old-owner") is False
    assert fake_redis.get(lock_key) == "worker-new-owner"
    assert _release_snap_inflight_lock(fake_redis, lock_key, "worker-new-owner") is True
    assert fake_redis.get(lock_key) is None

    # TTL kedaluwarsa memungkinkan worker baru memperoleh lock
    assert _acquire_snap_inflight_lock(fake_redis, lock_key, "worker-crashed", 1) is True
    time.sleep(1.05)
    assert _acquire_snap_inflight_lock(fake_redis, lock_key, "worker-recovery", 10) is True
    assert _release_snap_inflight_lock(fake_redis, lock_key, "worker-recovery") is True

    # Jika ownership hilang sebelum HTTP (simulasi worker pause sebelum renew pre-HTTP), jangan panggil Midtrans
    client = nv01_app.test_client()
    _login(client, cust_id)
    with (
        patch("app.utils.midtrans_service._renew_snap_inflight_lock", return_value=False),
        patch("app.utils.midtrans_service.requests.post") as mock_post,
    ):
        r_lost = client.post("/orders/ORD-NV01-LUA/midtrans/token")
    mock_post.assert_not_called()
    assert r_lost.status_code == 409


def test_nv01_lease_heartbeat_extends_lock_and_http_timeout_releases_lock(nv01_app):
    import time

    fake_redis = ThreadSafeFakeRedis()
    nv01_app.config["MIDTRANS_SNAP_REDIS_CLIENT"] = fake_redis
    nv01_app.config["MIDTRANS_SNAP_LOCK_TTL"] = 1

    cust_id, _ = _seed_order(nv01_app, order_id="ORD-NV01-HB", snap_token=None, qty=1)
    lock_key = get_snap_inflight_lock_key("ORD-NV01-HB")
    client = nv01_app.test_client()
    _login(client, cust_id)

    # HTTP timeout melepas Redis lock sehingga retry berikutnya berhasil
    with patch("app.utils.midtrans_service.requests.post", side_effect=requests.Timeout("timeout")):
        r_tout = client.post("/orders/ORD-NV01-HB/midtrans/token")
    assert r_tout.status_code == 502
    assert fake_redis.get(lock_key) is None

    # HTTP lebih lama dari 1s tetap terjaga oleh lease heartbeat (~0.33s interval), lalu dilepas sesudah commit
    seen_lock_alive = []

    def _slow_within_heartbeat(*args, **kwargs):
        time.sleep(1.15)
        seen_lock_alive.append(fake_redis.get(lock_key) is not None)
        return _mock_snap_ok("snap-hb-ok")

    with patch("app.utils.midtrans_service.requests.post", side_effect=_slow_within_heartbeat):
        r_ok = client.post("/orders/ORD-NV01-HB/midtrans/token")
    assert r_ok.status_code == 200
    assert r_ok.get_json()["snap_token"] == "snap-hb-ok"
    assert seen_lock_alive == [True]
    assert fake_redis.get(lock_key) is None
