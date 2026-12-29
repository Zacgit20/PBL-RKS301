import io
import os
import sys
from datetime import datetime, timedelta, timezone
from decimal import Decimal
from unittest.mock import MagicMock, patch

sys.path.insert(
    0,
    os.path.abspath(os.path.join(os.path.dirname(__file__), "../..")),
)

import pytest
from flask import Flask
from PIL import Image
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
from app.utils.cancellations import (
    expire_stale_manual_orders,
    register_cli_commands,
)
import app.utils.midtrans_service as midtrans_service
from app.utils.midtrans_service import ThreadSafeFakeRedis

TEST_SERVER_KEY = "SB-Mid-server-UNITTEST-ONLY-KEY"
TEST_CLIENT_KEY = "SB-Mid-client-UNITTEST-ONLY-KEY"


def _make_png_bytes():
    buf = io.BytesIO()
    img = Image.new("RGB", (32, 32), color=(37, 99, 235))
    img.save(buf, format="PNG")
    buf.seek(0)
    return buf.getvalue()


@pytest.fixture
def nv02_app():
    import tempfile

    with tempfile.TemporaryDirectory() as upload_dir:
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
            PAYMENT_PROOF_UPLOAD_FOLDER=upload_dir,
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
        register_cli_commands(test_app)

        with test_app.app_context():
            db.create_all()
            cust = User(
                name="Customer NV02",
                email="nv02.cust@example.com",
                phone="081234567890",
                password_hash=generate_password_hash("Password123!"),
                role="Pelanggan",
                status="Aktif",
            )
            admin = User(
                name="Admin NV02",
                email="nv02.admin@example.com",
                phone="081234567899",
                password_hash=generate_password_hash("AdminPass123!"),
                role="Admin",
                status="Aktif",
            )
            prod = Product(
                sku="ITC-NV02",
                name="Router MikroTik NV02",
                category="Aksesori",
                price_num=Decimal("500000.00"),
                stock=20,
                specs="Gigabit",
                image="uploads/products/test.jpg",
                is_active=True,
            )
            db.session.add_all([cust, admin, prod])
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


def _seed_order(
    app,
    order_id,
    method="Transfer BCA",
    order_status="Menunggu Pembayaran",
    payment_status="Menunggu Pembayaran",
    age_delta=timedelta(hours=25),
    qty=2,
    proof_status=None,
    with_pending_cancel=False,
    now=None,
):
    ref_now = now or datetime.now(timezone.utc).replace(tzinfo=None)
    created_at = ref_now - age_delta
    with app.app_context():
        cust = User.query.filter_by(email="nv02.cust@example.com").first()
        prod = Product.query.first()
        if order_status != "Dibatalkan":
            prod.stock -= qty
        total = prod.price_num * qty + Decimal("35000.00")
        order = Order(
            id=order_id,
            user_id=cust.id,
            total_amount=total,
            shipping_fee=Decimal("35000.00"),
            status=order_status,
            recipient_name=cust.name,
            recipient_phone=cust.phone,
            shipping_address="Jl. Batam No. 2",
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
                method=method,
                status=payment_status,
            )
        )
        db.session.flush()
        if proof_status is not None:
            db.session.add(
                PaymentProof(
                    payment_id=f"PAY-{order.id}",
                    filename=f"proof_{order.id}.jpg",
                    review_status=proof_status,
                )
            )
        if with_pending_cancel:
            db.session.add(
                OrderCancellationRequest(
                    order_id=order.id,
                    user_id=cust.id,
                    reason_category="Berubah pikiran",
                    previous_order_status=order_status,
                    status="Menunggu Persetujuan",
                    stock_restored=False,
                )
            )
        db.session.commit()
        return cust.id, total


def test_nv02_expiry_boundaries_and_manual_methods(nv02_app):
    fixed_now = datetime(2026, 12, 25, 12, 0, 0)
    # 1. Belum mencapai 24 jam -> tidak kedaluwarsa
    _seed_order(nv02_app, "ORD-NV2-UNDER", method="Transfer BCA", age_delta=timedelta(hours=23, minutes=59), qty=2, now=fixed_now)
    # 2. Tepat 24 jam -> kedaluwarsa
    _seed_order(nv02_app, "ORD-NV2-EXACT", method="Transfer Mandiri", age_delta=timedelta(hours=24), qty=2, now=fixed_now)
    # 3. Melewati 24 jam & status Ditolak melewati 24 jam -> kedaluwarsa
    _seed_order(nv02_app, "ORD-NV2-OVER", method="Transfer BRI", age_delta=timedelta(hours=26), qty=2, now=fixed_now)
    _seed_order(nv02_app, "ORD-NV2-REJ", method="Transfer BCA", payment_status="Ditolak", proof_status="Ditolak", age_delta=timedelta(hours=30), qty=2, now=fixed_now)

    with nv02_app.app_context():
        # Awal stok 20 - 8 = 12
        assert Product.query.first().stock == 12
        summary = expire_stale_manual_orders(batch_size=2, now=fixed_now)

    assert summary == {"checked": 3, "expired": 3, "skipped": 0, "failed": 0}

    with nv02_app.app_context():
        assert db.session.get(Order, "ORD-NV2-UNDER").status == "Menunggu Pembayaran"
        assert Payment.query.filter_by(order_id="ORD-NV2-UNDER").first().status == "Menunggu Pembayaran"

        for oid in ("ORD-NV2-EXACT", "ORD-NV2-OVER", "ORD-NV2-REJ"):
            assert db.session.get(Order, oid).status == "Dibatalkan"
            assert Payment.query.filter_by(order_id=oid).first().status == "Dibatalkan"
            req = OrderCancellationRequest.query.filter_by(order_id=oid).first()
            assert req is not None
            assert req.status == "Dibatalkan Otomatis"
            assert req.stock_restored is True

        # 3 order x qty 2 kembali: 12 + 6 = 18 (ORD-NV2-UNDER masih menahan 2)
        assert Product.query.first().stock == 18

    # Jalankan ulang -> idempotent, stok tidak bertambah lagi
    with nv02_app.app_context():
        second = expire_stale_manual_orders(batch_size=2, now=fixed_now)
        assert second == {"checked": 0, "expired": 0, "skipped": 0, "failed": 0}
        assert Product.query.first().stock == 18


def test_nv02_excludes_midtrans_waiting_approval_approved_shipped_and_pending_cancel(nv02_app):
    fixed_now = datetime(2026, 12, 25, 12, 0, 0)
    age = timedelta(hours=48)
    _seed_order(nv02_app, "ORD-EX-MID", method="Midtrans Snap", age_delta=age, qty=1, now=fixed_now)
    _seed_order(nv02_app, "ORD-EX-WAIT", method="Transfer BCA", payment_status="Menunggu Approval", proof_status="Menunggu", age_delta=age, qty=1, now=fixed_now)
    _seed_order(nv02_app, "ORD-EX-APP", method="Transfer BCA", order_status="Diproses", payment_status="Disetujui", proof_status="Disetujui", age_delta=age, qty=1, now=fixed_now)
    _seed_order(nv02_app, "ORD-EX-SHIP", method="Transfer Mandiri", order_status="Dikirim", payment_status="Disetujui", proof_status="Disetujui", age_delta=age, qty=1, now=fixed_now)
    _seed_order(nv02_app, "ORD-EX-PC", method="Transfer BRI", with_pending_cancel=True, age_delta=age, qty=1, now=fixed_now)
    _seed_order(nv02_app, "ORD-EX-REC", method="Midtrans Snap", order_status="Dibatalkan", payment_status="Perlu Rekonsiliasi", age_delta=age, qty=1, now=fixed_now)

    with nv02_app.app_context():
        stock_before = Product.query.first().stock
        summary = expire_stale_manual_orders(batch_size=2, now=fixed_now)

    # Hanya ORD-EX-PC terambil oleh kandidat SQL awal, lalu dilewati di bawah lock
    assert summary == {"checked": 1, "expired": 0, "skipped": 1, "failed": 0}
    with nv02_app.app_context():
        assert Product.query.first().stock == stock_before
        assert db.session.get(Order, "ORD-EX-MID").status == "Menunggu Pembayaran"
        assert db.session.get(Order, "ORD-EX-WAIT").status == "Menunggu Pembayaran"
        assert Payment.query.filter_by(order_id="ORD-EX-WAIT").first().status == "Menunggu Approval"
        assert db.session.get(Order, "ORD-EX-APP").status == "Diproses"
        assert db.session.get(Order, "ORD-EX-SHIP").status == "Dikirim"
        assert db.session.get(Order, "ORD-EX-PC").status == "Menunggu Pembayaran"
        assert Payment.query.filter_by(order_id="ORD-EX-REC").first().status == "Perlu Rekonsiliasi"


def test_nv02_cli_command_runs_idempotently_and_customer_ui_hides_24h(nv02_app):
    cust_id, _ = _seed_order(nv02_app, "ORD-NV2-CLI", method="Transfer Mandiri", age_delta=timedelta(hours=25), qty=3)

    runner = nv02_app.test_cli_runner()
    res1 = runner.invoke(args=["expire-manual-orders", "--batch-size", "10"])
    assert res1.exit_code == 0
    assert "Checked=1 Expired=1 Skipped=0 Failed=0" in res1.output

    res2 = runner.invoke(args=["expire-manual-orders"])
    assert res2.exit_code == 0
    assert "Checked=0 Expired=0 Skipped=0 Failed=0" in res2.output

    client = nv02_app.test_client()
    _login(client, cust_id)
    detail_html = client.get("/orders/ORD-NV2-CLI").get_data(as_text=True)
    assert "Dibatalkan" in detail_html
    assert "Pembayaran Kedaluwarsa" in detail_html
    # Pastikan tidak menampilkan countdown maupun batas pembayaran 24 jam di UI Customer
    assert "24 jam" not in detail_html.lower()


def test_nv02_upload_payment_proof_expires_late_manual_order_without_accepting_proof(nv02_app):
    cust_id, _ = _seed_order(nv02_app, "ORD-NV2-UPL", method="Transfer BCA", age_delta=timedelta(hours=26), qty=2)
    client = nv02_app.test_client()
    _login(client, cust_id)

    resp = client.post(
        "/orders/ORD-NV2-UPL/payment-proof",
        data={"payment_proof": (io.BytesIO(_make_png_bytes()), "bukti.png")},
        content_type="multipart/form-data",
        follow_redirects=False,
    )
    assert resp.status_code == 302

    with client.session_transaction() as sess:
        flashes = [m.lower() for _, m in sess.get("_flashes", [])]
    assert any("kedaluwarsa" in m and "pesanan baru" in m for m in flashes), flashes
    assert not any("24 jam" in m for m in flashes)

    with nv02_app.app_context():
        assert db.session.get(Order, "ORD-NV2-UPL").status == "Dibatalkan"
        assert Payment.query.filter_by(order_id="ORD-NV2-UPL").first().status == "Dibatalkan"
        assert PaymentProof.query.filter_by(payment_id="PAY-ORD-NV2-UPL").count() == 0
        assert Product.query.first().stock == 20


def test_nv02_commit_failure_rolls_back_and_midtrans_late_polling_and_admin_intact(nv02_app):
    _seed_order(nv02_app, "ORD-NV2-FAIL", method="Transfer BCA", age_delta=timedelta(hours=26), qty=2)
    _seed_order(nv02_app, "ORD-NV2-OK", method="Transfer BRI", age_delta=timedelta(hours=26), qty=2)
    _, mid_total = _seed_order(nv02_app, "ORD-NV2-MID", method="Midtrans Snap", age_delta=timedelta(hours=26), qty=1)

    orig_commit = db.session.commit
    state = {"calls": 0}

    def _fail_first_commit():
        state["calls"] += 1
        if state["calls"] == 1:
            raise RuntimeError("simulated db error")
        return orig_commit()

    with nv02_app.app_context():
        with (
            patch("app.utils.cancellations.db.session.commit", side_effect=_fail_first_commit),
            patch("app.utils.cancellations.db.session.rollback", wraps=db.session.rollback) as spy_rb,
        ):
            summary = expire_stale_manual_orders(batch_size=1)

    # Kegagalan di ORD-NV2-FAIL tidak menggagalkan ORD-NV2-OK dalam batch berikutnya
    assert summary == {"checked": 2, "expired": 1, "skipped": 0, "failed": 1}
    assert spy_rb.call_count >= 1

    with nv02_app.app_context():
        assert db.session.get(Order, "ORD-NV2-FAIL").status == "Menunggu Pembayaran"
        assert db.session.get(Order, "ORD-NV2-OK").status == "Dibatalkan"
        cust_id = User.query.filter_by(email="nv02.cust@example.com").first().id

    # Polling settlement Midtrans yang datang terlambat (>24 jam) tetap diproses normal
    gross = f"{int(mid_total)}.00"
    client = nv02_app.test_client()
    _login(client, cust_id)
    poll_resp_mock = MagicMock()
    poll_resp_mock.status_code = 200
    poll_resp_mock.json.return_value = {
        "order_id": "ORD-NV2-MID",
        "status_code": "200",
        "gross_amount": gross,
        "currency": "IDR",
        "transaction_status": "settlement",
        "transaction_id": "tx-nv2-mid",
        "payment_type": "bank_transfer",
    }
    with patch.object(midtrans_service, "get_snap_redis_client", return_value=ThreadSafeFakeRedis()):
        with patch("app.utils.midtrans_service.requests.get", return_value=poll_resp_mock):
            poll_res = client.post("/orders/ORD-NV2-MID/midtrans/status")
    assert poll_res.status_code == 200
    with nv02_app.app_context():
        assert db.session.get(Order, "ORD-NV2-MID").status == "Diproses"
        assert Payment.query.filter_by(order_id="ORD-NV2-MID").first().status == "Disetujui"

    # Admin halaman pembayaran, pesanan, dan pembatalan tetap berfungsi
    with nv02_app.app_context():
        adm_id = User.query.filter_by(email="nv02.admin@example.com").first().id
    adm_client = nv02_app.test_client()
    _login(adm_client, adm_id, role="Admin")
    assert adm_client.get("/admin/payments?status=all").status_code == 200
    assert adm_client.get("/admin/orders?status=all").status_code == 200
    c_html = adm_client.get("/admin/cancellations?status=Dibatalkan+Otomatis").get_data(as_text=True)
    assert "ORD-NV2-OK" in c_html
