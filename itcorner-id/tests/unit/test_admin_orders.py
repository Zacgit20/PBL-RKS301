import logging
import os
import re
import sys
from decimal import Decimal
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
    Product,
    User,
)
from app.routes import register_blueprints


@pytest.fixture
def f02_app():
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
            name="Budi Pelanggan",
            email="budi.f02@example.com",
            phone="081234567890",
            password_hash=generate_password_hash("Password123!"),
            role="Pelanggan",
            status="Aktif",
        )
        admin = User(
            name="Admin F02",
            email="admin.f02@example.com",
            phone="081234567899",
            password_hash=generate_password_hash("AdminPass123!"),
            role="Admin",
            status="Aktif",
        )
        product = Product(
            sku="ITC-F02-01",
            name="Monitor Gaming 27",
            category="Monitor",
            price_num=Decimal("2500000.00"),
            stock=10,
            specs="144Hz IPS",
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


def _login(client, user_id, role):
    with client.session_transaction() as sess:
        sess["user_id"] = user_id
        sess["role"] = role


def _seed_order(
    app,
    order_id,
    order_status="Diproses",
    payment_status="Disetujui",
    payment_method="Transfer BCA",
    customer_note=None,
    with_pending_cancel=False,
    qty=2,
):
    with app.app_context():
        customer = User.query.filter_by(email="budi.f02@example.com").first()
        admin = User.query.filter_by(email="admin.f02@example.com").first()
        product = Product.query.first()
        shipping_fee = Decimal("35000.00")
        total = product.price_num * qty + shipping_fee

        order = Order(
            id=order_id,
            user_id=customer.id,
            total_amount=total,
            shipping_fee=shipping_fee,
            status=order_status,
            recipient_name="Budi Penerima",
            recipient_phone="081234567890",
            shipping_address="Jl. Ahmad Yani No. 10",
            province="Kepulauan Riau",
            city="Batam",
            district="Batam Kota",
            postal_code="29444",
            customer_note=customer_note,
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
        if payment_status is not None:
            db.session.add(
                Payment(
                    id=f"PAY-{order_id}",
                    user_id=customer.id,
                    order_id=order.id,
                    amount_num=total,
                    method=payment_method,
                    status=payment_status,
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
        return admin.id, customer.id


def test_admin_orders_authorization_and_csrf(f02_app):
    admin_id, cust_id = _seed_order(f02_app, "ORD-F02-AUTH")
    client = f02_app.test_client()

    # Anonim -> redirect login
    assert client.get("/admin/orders", follow_redirects=False).status_code == 302
    assert client.post(
        "/admin/orders/action",
        data={"order_id": "ORD-F02-AUTH", "target_status": "Dikirim"},
        follow_redirects=False,
    ).status_code == 302

    # Pelanggan -> 404
    _login(client, cust_id, "Pelanggan")
    assert client.get("/admin/orders").status_code == 404
    assert client.post(
        "/admin/orders/action",
        data={"order_id": "ORD-F02-AUTH", "target_status": "Dikirim"},
    ).status_code == 404

    # CSRF enforced saat aktif
    _login(client, admin_id, "Admin")
    f02_app.config["WTF_CSRF_ENABLED"] = True
    try:
        no_csrf = client.post(
            "/admin/orders/action",
            data={"order_id": "ORD-F02-AUTH", "target_status": "Dikirim"},
        )
        assert no_csrf.status_code == 400

        page = client.get("/admin/orders?order=ORD-F02-AUTH")
        assert page.status_code == 200
        match = re.search(
            r'name="csrf_token"\s+value="([^"]+)"',
            page.get_data(as_text=True),
        )
        assert match is not None
        with_csrf = client.post(
            "/admin/orders/action",
            data={
                "csrf_token": match.group(1),
                "order_id": "ORD-F02-AUTH",
                "target_status": "Dikirim",
            },
            follow_redirects=False,
        )
        assert with_csrf.status_code == 302
    finally:
        f02_app.config["WTF_CSRF_ENABLED"] = False


def test_admin_orders_list_filter_search_and_detail_rendering(f02_app):
    admin_id, _ = _seed_order(
        f02_app,
        "ORD-F02-PROC",
        order_status="Diproses",
        payment_status="Disetujui",
        customer_note="Packing kayu",
    )
    _seed_order(
        f02_app,
        "ORD-F02-SHIP",
        order_status="Dikirim",
        payment_status="Disetujui",
    )
    _seed_order(
        f02_app,
        "ORD-F02-100%_ESC",
        order_status="Selesai",
        payment_status="Disetujui",
    )
    client = f02_app.test_client()
    _login(client, admin_id, "Admin")

    resp_proc = client.get("/admin/orders?status=Diproses&order=ORD-F02-PROC")
    assert resp_proc.status_code == 200
    html_proc = resp_proc.get_data(as_text=True)
    assert "ORD-F02-PROC" in html_proc
    assert "ORD-F02-SHIP" not in html_proc
    assert "Jl. Ahmad Yani No. 10" in html_proc
    assert "Packing kayu" in html_proc
    assert "Tandai Pesanan Dikirim" in html_proc

    # Escaping wildcard %/_ di pencarian
    resp_esc = client.get("/admin/orders?q=100%25_")
    assert resp_esc.status_code == 200
    html_esc = resp_esc.get_data(as_text=True)
    assert "ORD-F02-100%_ESC" in html_esc
    assert "ORD-F02-PROC" not in html_esc


def test_admin_order_valid_transitions_dashboard_and_customer_effects(f02_app, caplog):
    admin_id, cust_id = _seed_order(
        f02_app,
        "ORD-F02-FLOW",
        order_status="Diproses",
        payment_status="Disetujui",
        qty=2,
    )
    _seed_order(
        f02_app,
        "ORD-F02-PROC2",
        order_status="Diproses",
        payment_status="Disetujui",
        qty=1,
    )
    client = f02_app.test_client()
    _login(client, admin_id, "Admin")

    # Dashboard menampilkan hitungan diproses=2, dikirim=0, selesai=0
    dash_before = client.get("/admin/dashboard")
    assert dash_before.status_code == 200
    dash_html = dash_before.get_data(as_text=True)
    assert 'Kelola pesanan' in dash_html
    assert re.search(r"Diproses</p>\s*<p[^>]*>2</p>", dash_html)
    assert re.search(r"Dikirim</p>\s*<p[^>]*>0</p>", dash_html)

    # Diproses -> Dikirim
    with caplog.at_level(logging.INFO):
        r_ship = client.post(
            "/admin/orders/action",
            data={"order_id": "ORD-F02-FLOW", "target_status": "Dikirim"},
            follow_redirects=True,
        )
    assert r_ship.status_code == 200
    assert "berhasil diperbarui menjadi Dikirim" in r_ship.get_data(as_text=True)
    assert "ORDER STATUS UPDATED:" in caplog.text
    assert "dari Diproses menjadi Dikirim" in caplog.text

    dash_mid = client.get("/admin/dashboard").get_data(as_text=True)
    assert re.search(r"Diproses</p>\s*<p[^>]*>1</p>", dash_mid)
    assert re.search(r"Dikirim</p>\s*<p[^>]*>1</p>", dash_mid)

    # Customer tidak bisa membatalkan pesanan setelah status Dikirim
    _login(client, cust_id, "Pelanggan")
    detail_ship = client.get("/orders/ORD-F02-FLOW").get_data(as_text=True)
    assert "sedang dikirim" in detail_ship.lower()
    cancel_ship = client.post(
        "/orders/ORD-F02-FLOW/cancel",
        data={"reason_category": "Berubah pikiran", "reason_detail": ""},
        follow_redirects=True,
    )
    assert "tidak dapat dibatalkan" in cancel_ship.get_data(as_text=True).lower()

    # Dikirim -> Selesai
    _login(client, admin_id, "Admin")
    r_done = client.post(
        "/admin/orders/action",
        data={"order_id": "ORD-F02-FLOW", "target_status": "Selesai"},
        follow_redirects=True,
    )
    assert r_done.status_code == 200
    assert "berhasil diperbarui menjadi Selesai" in r_done.get_data(as_text=True)

    with f02_app.app_context():
        assert db.session.get(Order, "ORD-F02-FLOW").status == "Selesai"
        assert Payment.query.filter_by(order_id="ORD-F02-FLOW").first().status == "Disetujui"
        assert Product.query.first().stock == 10

    dash_after = client.get("/admin/dashboard").get_data(as_text=True)
    assert re.search(r"Dikirim</p>\s*<p[^>]*>0</p>", dash_after)
    assert re.search(r"Selesai</p>\s*<p[^>]*>1</p>", dash_after)


@pytest.mark.parametrize(
    "start_status,target_status",
    [
        ("Menunggu Pembayaran", "Dikirim"),
        ("Menunggu Pembayaran", "Selesai"),
        ("Dibatalkan", "Dikirim"),
        ("Dibatalkan", "Selesai"),
        ("Diproses", "Selesai"),
        ("Selesai", "Dikirim"),
        ("Selesai", "Selesai"),
        ("Dikirim", "Invalid"),
        ("Diproses", "Diproses"),
        ("Diproses", "Dibatalkan"),
    ],
)
def test_admin_order_invalid_transitions_rejected_and_rolled_back(
    f02_app,
    start_status,
    target_status,
):
    oid = f"ORD-F02-INV-{start_status[:4].upper()}-{target_status[:4].upper()}"
    admin_id, _ = _seed_order(
        f02_app,
        oid,
        order_status=start_status,
        payment_status="Disetujui",
    )
    client = f02_app.test_client()
    _login(client, admin_id, "Admin")

    with patch("app.routes.admin.db.session.rollback", wraps=db.session.rollback) as spy_rb:
        resp = client.post(
            "/admin/orders/action",
            data={"order_id": oid, "target_status": target_status},
            follow_redirects=True,
        )
    assert resp.status_code == 200
    if target_status in ("Dikirim", "Selesai"):
        assert spy_rb.call_count >= 1
    with f02_app.app_context():
        assert db.session.get(Order, oid).status == start_status


@pytest.mark.parametrize(
    "pay_status",
    [
        "Menunggu Pembayaran",
        "Menunggu Approval",
        "Ditolak",
        "Dibatalkan",
        "Perlu Rekonsiliasi",
        None,
    ],
)
def test_admin_order_transition_blocked_when_payment_not_approved(f02_app, pay_status):
    oid = f"ORD-F02-PAY-{(pay_status or 'NONE')[:5].upper()}"
    admin_id, _ = _seed_order(
        f02_app,
        oid,
        order_status="Diproses",
        payment_status=pay_status,
    )
    client = f02_app.test_client()
    _login(client, admin_id, "Admin")

    with patch("app.routes.admin.db.session.rollback", wraps=db.session.rollback) as spy_rb:
        resp = client.post(
            "/admin/orders/action",
            data={"order_id": oid, "target_status": "Dikirim"},
            follow_redirects=True,
        )
    assert resp.status_code == 200
    assert "pembayaran belum berstatus disetujui" in resp.get_data(as_text=True).lower()
    assert spy_rb.call_count >= 1

    with f02_app.app_context():
        assert db.session.get(Order, oid).status == "Diproses"
        if pay_status is not None:
            assert Payment.query.filter_by(order_id=oid).first().status == pay_status


@pytest.mark.parametrize("start_status,target_status", [("Diproses", "Dikirim"), ("Dikirim", "Selesai")])
def test_admin_order_transition_blocked_when_cancellation_pending(
    f02_app,
    start_status,
    target_status,
):
    oid = f"ORD-F02-PEND-{start_status[:4].upper()}"
    admin_id, _ = _seed_order(
        f02_app,
        oid,
        order_status=start_status,
        payment_status="Disetujui",
        with_pending_cancel=True,
    )
    client = f02_app.test_client()
    _login(client, admin_id, "Admin")

    page = client.get(f"/admin/orders?order={oid}")
    assert "pembaruan status ditahan" in page.get_data(as_text=True).lower()
    assert "Tandai Pesanan" not in page.get_data(as_text=True)

    with patch("app.routes.admin.db.session.rollback", wraps=db.session.rollback) as spy_rb:
        resp = client.post(
            "/admin/orders/action",
            data={"order_id": oid, "target_status": target_status},
            follow_redirects=True,
        )
    assert resp.status_code == 200
    assert "permintaan pembatalan" in resp.get_data(as_text=True).lower()
    assert spy_rb.call_count >= 1

    with f02_app.app_context():
        assert db.session.get(Order, oid).status == start_status


def test_admin_order_lock_order_and_commit_failure_rollback(f02_app):
    admin_id, _ = _seed_order(
        f02_app,
        "ORD-F02-LOCK",
        order_status="Diproses",
        payment_status="Disetujui",
    )
    client = f02_app.test_client()
    _login(client, admin_id, "Admin")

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
        resp_ok = client.post(
            "/admin/orders/action",
            data={"order_id": "ORD-F02-LOCK", "target_status": "Dikirim"},
            follow_redirects=False,
        )
    assert resp_ok.status_code == 302
    assert locked_tables == ["orders", "payments", "order_cancellation_requests"]

    # Gagal commit DB pada transisi Dikirim -> Selesai harus rollback utuh
    with patch("app.routes.admin.db.session.commit", side_effect=RuntimeError("db fail")), patch(
        "app.routes.admin.db.session.rollback",
        wraps=db.session.rollback,
    ) as spy_rb:
        resp_fail = client.post(
            "/admin/orders/action",
            data={"order_id": "ORD-F02-LOCK", "target_status": "Selesai"},
            follow_redirects=True,
        )
    assert resp_fail.status_code == 200
    assert "gagal memperbarui status pesanan" in resp_fail.get_data(as_text=True).lower()
    assert spy_rb.call_count >= 1
    with f02_app.app_context():
        assert db.session.get(Order, "ORD-F02-LOCK").status == "Dikirim"

    # Order tidak ditemukan -> rollback bersih
    with patch("app.routes.admin.db.session.rollback", wraps=db.session.rollback) as spy_rb_missing:
        resp_missing = client.post(
            "/admin/orders/action",
            data={"order_id": "ORD-TIDAK-ADA", "target_status": "Dikirim"},
            follow_redirects=True,
        )
    assert resp_missing.status_code == 200
    assert "pesanan tidak ditemukan" in resp_missing.get_data(as_text=True).lower()
    assert spy_rb_missing.call_count >= 1
