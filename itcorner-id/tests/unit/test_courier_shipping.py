import logging
import os
import re
import sys
from datetime import datetime, timedelta
from decimal import Decimal
from unittest.mock import patch

sys.path.insert(
    0,
    os.path.abspath(os.path.join(os.path.dirname(__file__), "../..")),
)

import pytest
from alembic.config import Config
from alembic.script import ScriptDirectory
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
from app.utils.notifications import build_order_notification
from app.utils.shipping import build_shipping_history


@pytest.fixture
def ship_app():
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
        cust_a = User(
            name="Customer Kurir A",
            email="cust.kurir.a@example.com",
            phone="081234567801",
            password_hash=generate_password_hash("Password123!"),
            role="Pelanggan",
            status="Aktif",
        )
        cust_b = User(
            name="Customer Kurir B",
            email="cust.kurir.b@example.com",
            phone="081234567802",
            password_hash=generate_password_hash("Password123!"),
            role="Pelanggan",
            status="Aktif",
        )
        admin = User(
            name="Admin Kurir",
            email="admin.kurir@example.com",
            phone="081234567899",
            password_hash=generate_password_hash("AdminPass123!"),
            role="Admin",
            status="Aktif",
        )
        product = Product(
            sku="ITC-SHIP-01",
            name="Keyboard Mekanikal Pro",
            category="Aksesori",
            price_num=Decimal("850000.00"),
            stock=10,
            specs="Hot-swap",
            image="uploads/products/test.jpg",
            is_active=True,
        )
        db.session.add_all([cust_a, cust_b, admin, product])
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
    customer_email="cust.kurir.a@example.com",
    with_pending_cancel=False,
    courier_name=None,
    tracking_number=None,
    shipping_note=None,
    qty=2,
):
    with app.app_context():
        customer = User.query.filter_by(email=customer_email).first()
        other = User.query.filter_by(email="cust.kurir.b@example.com").first()
        admin = User.query.filter_by(email="admin.kurir@example.com").first()
        product = Product.query.first()
        shipping_fee = Decimal("35000.00")
        total = product.price_num * qty + shipping_fee

        order = Order(
            id=order_id,
            user_id=customer.id,
            total_amount=total,
            shipping_fee=shipping_fee,
            status=order_status,
            recipient_name="Penerima Kurir",
            recipient_phone="081234567801",
            shipping_address="Jl. Sudirman No. 15",
            province="Kepulauan Riau",
            city="Batam",
            district="Batam Kota",
            postal_code="29444",
            courier_name=courier_name,
            tracking_number=tracking_number,
            shipping_note=shipping_note,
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
        return admin.id, customer.id, other.id


def test_admin_save_courier_and_full_shipping_flow(ship_app, caplog):
    admin_id, cust_id, _ = _seed_order(ship_app, "ORD-SHIP-FLOW")
    client = ship_app.test_client()
    _login(client, admin_id, "Admin")

    # Simpan informasi pengiriman saat status masih Diproses
    with caplog.at_level(logging.INFO):
        r_save = client.post(
            "/admin/orders/action",
            data={
                "order_id": "ORD-SHIP-FLOW",
                "action_type": "save_shipping",
                "courier_name": "JNE",
                "tracking_number": "JNE-SIM-001234",
                "shipping_note": "Paket dibungkus bubble wrap tebal",
            },
            follow_redirects=True,
        )
    assert r_save.status_code == 200
    assert "berhasil disimpan" in r_save.get_data(as_text=True).lower()
    assert "ORDER SHIPPING UPDATED:" in caplog.text

    with ship_app.app_context():
        order = db.session.get(Order, "ORD-SHIP-FLOW")
        assert order.status == "Diproses"
        assert order.courier_name == "JNE"
        assert order.tracking_number == "JNE-SIM-001234"
        assert order.shipping_note == "Paket dibungkus bubble wrap tebal"
        assert order.shipping_updated_at is not None
        assert order.shipped_at is None
        assert order.delivered_at is None

    # Pencarian admin berdasarkan nomor resi & kurir bekerja
    search_html = client.get("/admin/orders?q=JNE-SIM-001234").get_data(as_text=True)
    assert "ORD-SHIP-FLOW" in search_html
    assert "JNE" in search_html

    # Transisi Diproses -> Dikirim dengan form pengiriman
    r_ship = client.post(
        "/admin/orders/action",
        data={
            "order_id": "ORD-SHIP-FLOW",
            "target_status": "Dikirim",
            "shipping_form_submitted": "1",
            "courier_name": "SiCepat",
            "tracking_number": "SICEPAT-998877",
            "shipping_note": "Diserahkan ke gerai SiCepat",
        },
        follow_redirects=True,
    )
    assert r_ship.status_code == 200
    assert "berhasil diperbarui menjadi Dikirim" in r_ship.get_data(as_text=True)

    with ship_app.app_context():
        order = db.session.get(Order, "ORD-SHIP-FLOW")
        assert order.status == "Dikirim"
        assert order.courier_name == "SiCepat"
        assert order.tracking_number == "SICEPAT-998877"
        assert order.shipping_note == "Diserahkan ke gerai SiCepat"
        assert order.shipped_at is not None
        saved_shipped_at = order.shipped_at

    # Customer melihat informasi kurir, resi, catatan, label simulasi, dan riwayat
    _login(client, cust_id, "Pelanggan")
    cust_html = client.get("/orders/ORD-SHIP-FLOW").get_data(as_text=True)
    assert "SiCepat" in cust_html
    assert "SICEPAT-998877" in cust_html
    assert "Diserahkan ke gerai SiCepat" in cust_html
    assert "Simulasi Pengiriman Manual" in cust_html
    assert "bukan pelacakan otomatis" in cust_html
    assert "Pesanan Dikirim (Simulasi)" in cust_html
    assert "Tandai Pesanan" not in cust_html
    assert "Simpan Informasi Pengiriman" not in cust_html

    # Transisi Dikirim -> Selesai mempertahankan info kurir & tidak mengubah stok/payment
    _login(client, admin_id, "Admin")
    r_done = client.post(
        "/admin/orders/action",
        data={"order_id": "ORD-SHIP-FLOW", "target_status": "Selesai"},
        follow_redirects=True,
    )
    assert r_done.status_code == 200
    assert "berhasil diperbarui menjadi Selesai" in r_done.get_data(as_text=True)

    with ship_app.app_context():
        order = db.session.get(Order, "ORD-SHIP-FLOW")
        assert order.status == "Selesai"
        assert order.courier_name == "SiCepat"
        assert order.tracking_number == "SICEPAT-998877"
        assert order.shipping_note == "Diserahkan ke gerai SiCepat"
        assert order.shipped_at == saved_shipped_at
        assert order.delivered_at is not None
        assert Payment.query.filter_by(order_id="ORD-SHIP-FLOW").first().status == "Disetujui"
        assert Product.query.first().stock == 10


def test_kurir_toko_allowed_without_tracking_number(ship_app):
    admin_id, cust_id, _ = _seed_order(ship_app, "ORD-SHIP-TOKO")
    client = ship_app.test_client()
    _login(client, admin_id, "Admin")

    r_save = client.post(
        "/admin/orders/action",
        data={
            "order_id": "ORD-SHIP-TOKO",
            "action_type": "save_shipping",
            "courier_name": "Kurir Toko",
            "tracking_number": "",
            "shipping_note": "Diantar kurir toko area Batam Kota",
        },
        follow_redirects=True,
    )
    assert r_save.status_code == 200
    assert "berhasil disimpan" in r_save.get_data(as_text=True).lower()

    r_ship = client.post(
        "/admin/orders/action",
        data={
            "order_id": "ORD-SHIP-TOKO",
            "target_status": "Dikirim",
            "shipping_form_submitted": "1",
            "courier_name": "Kurir Toko",
            "tracking_number": "",
            "shipping_note": "Sedang menuju alamat penerima",
        },
        follow_redirects=True,
    )
    assert r_ship.status_code == 200
    assert "berhasil diperbarui menjadi Dikirim" in r_ship.get_data(as_text=True)

    with ship_app.app_context():
        order = db.session.get(Order, "ORD-SHIP-TOKO")
        assert order.status == "Dikirim"
        assert order.courier_name == "Kurir Toko"
        assert order.tracking_number is None

    _login(client, cust_id, "Pelanggan")
    cust_html = client.get("/orders/ORD-SHIP-TOKO").get_data(as_text=True)
    assert "Kurir Toko" in cust_html
    assert "Tidak menggunakan nomor resi (Kurir Toko)" in cust_html
    assert "Sedang menuju alamat penerima" in cust_html


@pytest.mark.parametrize(
    "courier_name,tracking_number,shipping_note,expected_fragment",
    [
        ("", "JNE123", "", "nama kurir wajib dipilih"),
        ("Kurir Palsu", "RESI-1", "", "pilihan kurir tidak valid"),
        ("JNE", "", "", "nomor resi wajib diisi"),
        ("J&T Express", "<script>alert(1)</script>", "", "nomor resi hanya boleh"),
        ("SiCepat", "A" * 101, "", "maksimal 100 karakter"),
        ("POS Indonesia", "POS-12345", "x" * 501, "maksimal 500 karakter"),
    ],
)
def test_invalid_shipping_inputs_rejected(
    ship_app,
    courier_name,
    tracking_number,
    shipping_note,
    expected_fragment,
):
    oid = f"ORD-SHIP-INV-{abs(hash((courier_name, tracking_number, len(shipping_note)))) % 100000}"
    admin_id, _, _ = _seed_order(ship_app, oid)
    client = ship_app.test_client()
    _login(client, admin_id, "Admin")

    resp_save = client.post(
        "/admin/orders/action",
        data={
            "order_id": oid,
            "action_type": "save_shipping",
            "courier_name": courier_name,
            "tracking_number": tracking_number,
            "shipping_note": shipping_note,
        },
        follow_redirects=True,
    )
    assert resp_save.status_code == 200
    assert expected_fragment in resp_save.get_data(as_text=True).lower()

    resp_ship = client.post(
        "/admin/orders/action",
        data={
            "order_id": oid,
            "target_status": "Dikirim",
            "shipping_form_submitted": "1",
            "courier_name": courier_name,
            "tracking_number": tracking_number,
            "shipping_note": shipping_note,
        },
        follow_redirects=True,
    )
    assert resp_ship.status_code == 200
    assert expected_fragment in resp_ship.get_data(as_text=True).lower()

    with ship_app.app_context():
        order = db.session.get(Order, oid)
        assert order.status == "Diproses"
        assert order.courier_name is None
        assert order.tracking_number is None


@pytest.mark.parametrize(
    "order_status,payment_status,with_pending_cancel,expected_msg",
    [
        ("Menunggu Pembayaran", "Menunggu Pembayaran", False, "tidak dapat diubah saat pesanan berstatus menunggu pembayaran"),
        ("Dibatalkan", "Dibatalkan", False, "tidak dapat diubah saat pesanan berstatus dibatalkan"),
        ("Selesai", "Disetujui", False, "tidak dapat diubah saat pesanan berstatus selesai"),
        ("Diproses", "Menunggu Approval", False, "pembayaran belum berstatus disetujui"),
        ("Diproses", "Ditolak", False, "pembayaran belum berstatus disetujui"),
        ("Diproses", "Perlu Rekonsiliasi", False, "pembayaran belum berstatus disetujui"),
        ("Diproses", "Disetujui", True, "permintaan pembatalan"),
    ],
)
def test_save_shipping_blocked_by_order_payment_and_cancel_guards(
    ship_app,
    order_status,
    payment_status,
    with_pending_cancel,
    expected_msg,
):
    oid = f"ORD-SHIP-BLK-{order_status[:4].upper()}-{(payment_status or 'N')[:4].upper()}-{int(with_pending_cancel)}"
    admin_id, _, _ = _seed_order(
        ship_app,
        oid,
        order_status=order_status,
        payment_status=payment_status,
        with_pending_cancel=with_pending_cancel,
    )
    client = ship_app.test_client()
    _login(client, admin_id, "Admin")

    resp = client.post(
        "/admin/orders/action",
        data={
            "order_id": oid,
            "action_type": "save_shipping",
            "courier_name": "JNE",
            "tracking_number": "JNE-BLK-123",
            "shipping_note": "Test guard",
        },
        follow_redirects=True,
    )
    assert resp.status_code == 200
    assert expected_msg in resp.get_data(as_text=True).lower()

    with ship_app.app_context():
        order = db.session.get(Order, oid)
        assert order.courier_name is None
        assert order.tracking_number is None


def test_shipping_authorization_csrf_and_customer_isolation(ship_app):
    admin_id, cust_a_id, cust_b_id = _seed_order(
        ship_app,
        "ORD-SHIP-SEC",
        courier_name="J&T Express",
        tracking_number="JT-SEC-888",
        shipping_note="Rahasia A",
    )
    client = ship_app.test_client()

    # Anonim -> redirect login
    assert client.post(
        "/admin/orders/action",
        data={
            "order_id": "ORD-SHIP-SEC",
            "action_type": "save_shipping",
            "courier_name": "JNE",
            "tracking_number": "JNE-000",
        },
        follow_redirects=False,
    ).status_code == 302

    # Pelanggan B tidak bisa melihat pesanan A dan tidak bisa memodifikasi pengiriman
    _login(client, cust_b_id, "Pelanggan")
    assert client.get("/orders/ORD-SHIP-SEC").status_code == 404
    assert client.post(
        "/admin/orders/action",
        data={
            "order_id": "ORD-SHIP-SEC",
            "action_type": "save_shipping",
            "courier_name": "JNE",
            "tracking_number": "JNE-000",
        },
    ).status_code == 404

    # Pelanggan A juga tidak bisa memodifikasi pengiriman
    _login(client, cust_a_id, "Pelanggan")
    assert client.post(
        "/admin/orders/action",
        data={
            "order_id": "ORD-SHIP-SEC",
            "action_type": "save_shipping",
            "courier_name": "JNE",
            "tracking_number": "JNE-000",
        },
    ).status_code == 404

    # CSRF enforced saat aktif
    _login(client, admin_id, "Admin")
    ship_app.config["WTF_CSRF_ENABLED"] = True
    try:
        no_csrf = client.post(
            "/admin/orders/action",
            data={
                "order_id": "ORD-SHIP-SEC",
                "action_type": "save_shipping",
                "courier_name": "JNE",
                "tracking_number": "JNE-CSRF-1",
            },
        )
        assert no_csrf.status_code == 400

        page = client.get("/admin/orders?order=ORD-SHIP-SEC")
        match = re.search(
            r'name="csrf_token"\s+value="([^"]+)"',
            page.get_data(as_text=True),
        )
        assert match is not None
        with_csrf = client.post(
            "/admin/orders/action",
            data={
                "csrf_token": match.group(1),
                "order_id": "ORD-SHIP-SEC",
                "action_type": "save_shipping",
                "courier_name": "JNE",
                "tracking_number": "JNE-CSRF-1",
            },
            follow_redirects=False,
        )
        assert with_csrf.status_code == 302
    finally:
        ship_app.config["WTF_CSRF_ENABLED"] = False


def test_shipping_idempotency_and_lock_order(ship_app):
    admin_id, _, _ = _seed_order(ship_app, "ORD-SHIP-IDEMP")
    client = ship_app.test_client()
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
        r1 = client.post(
            "/admin/orders/action",
            data={
                "order_id": "ORD-SHIP-IDEMP",
                "action_type": "save_shipping",
                "courier_name": "JNE",
                "tracking_number": "JNE-IDEMP-1",
                "shipping_note": "Catatan sama",
            },
            follow_redirects=True,
        )
    assert r1.status_code == 200
    assert locked_tables == ["orders", "payments", "order_cancellation_requests"]

    # Set timestamp masa lalu untuk memastikan POST identik kedua tidak mengubah timestamp
    past_ts = datetime(2026, 12, 1, 10, 0, 0)
    with ship_app.app_context():
        order = db.session.get(Order, "ORD-SHIP-IDEMP")
        order.shipping_updated_at = past_ts
        db.session.commit()

    r2 = client.post(
        "/admin/orders/action",
        data={
            "order_id": "ORD-SHIP-IDEMP",
            "action_type": "save_shipping",
            "courier_name": "JNE",
            "tracking_number": "JNE-IDEMP-1",
            "shipping_note": "Catatan sama",
        },
        follow_redirects=True,
    )
    assert r2.status_code == 200
    assert "tidak ada perubahan baru" in r2.get_data(as_text=True).lower()

    with ship_app.app_context():
        order = db.session.get(Order, "ORD-SHIP-IDEMP")
        assert order.shipping_updated_at == past_ts
        history = build_shipping_history(order)
        assert sum(1 for h in history if h["title"] == "Informasi Pengiriman Disiapkan (Simulasi)") == 1

    # Kirim pertama sukses, kirim berulang ditolak tanpa mengubah shipped_at
    client.post(
        "/admin/orders/action",
        data={
            "order_id": "ORD-SHIP-IDEMP",
            "target_status": "Dikirim",
            "shipping_form_submitted": "1",
            "courier_name": "JNE",
            "tracking_number": "JNE-IDEMP-1",
            "shipping_note": "Catatan sama",
        },
        follow_redirects=False,
    )
    with ship_app.app_context():
        order = db.session.get(Order, "ORD-SHIP-IDEMP")
        first_shipped_at = order.shipped_at - timedelta(minutes=5)
        order.shipped_at = first_shipped_at
        db.session.commit()

    dup_ship = client.post(
        "/admin/orders/action",
        data={
            "order_id": "ORD-SHIP-IDEMP",
            "target_status": "Dikirim",
            "shipping_form_submitted": "1",
            "courier_name": "JNE",
            "tracking_number": "JNE-IDEMP-1",
        },
        follow_redirects=True,
    )
    assert dup_ship.status_code == 200
    assert "tidak diperbolehkan" in dup_ship.get_data(as_text=True).lower()

    with ship_app.app_context():
        assert db.session.get(Order, "ORD-SHIP-IDEMP").shipped_at == first_shipped_at


def test_customer_shipping_empty_and_cancelled_states_and_notification(ship_app):
    _, cust_id, _ = _seed_order(ship_app, "ORD-SHIP-EMPTY", order_status="Diproses")
    _seed_order(
        ship_app,
        "ORD-SHIP-CANCEL",
        order_status="Dibatalkan",
        payment_status="Dibatalkan",
    )
    _seed_order(
        ship_app,
        "ORD-SHIP-NOTIF",
        order_status="Dikirim",
        payment_status="Disetujui",
        courier_name="POS Indonesia",
        tracking_number="POS-777",
    )

    client = ship_app.test_client()
    _login(client, cust_id, "Pelanggan")

    empty_html = client.get("/orders/ORD-SHIP-EMPTY").get_data(as_text=True)
    assert "Informasi kurir dan nomor resi belum tersedia" in empty_html

    cancel_html = client.get("/orders/ORD-SHIP-CANCEL").get_data(as_text=True)
    assert "tidak dilanjutkan ke proses pengiriman" in cancel_html

    with ship_app.app_context():
        order = db.session.get(Order, "ORD-SHIP-NOTIF")
        payment = Payment.query.filter_by(order_id="ORD-SHIP-NOTIF").first()
        notif = build_order_notification(order, payment=payment)
        assert notif["title"] == "Pesanan ORD-SHIP-NOTIF sedang dikirim"
        assert "POS Indonesia" in notif["message"]
        assert "POS-777" in notif["message"]
        assert "simulasi pengiriman manual" in notif["message"].lower()


def test_admin_unpaid_order_notice_copy_and_alembic_single_head(ship_app):
    admin_id, _, _ = _seed_order(
        ship_app,
        "ORD-SHIP-UNPAID-UI",
        order_status="Menunggu Pembayaran",
        payment_status="Menunggu Pembayaran",
    )
    client = ship_app.test_client()
    _login(client, admin_id, "Admin")
    html = client.get("/admin/orders?order=ORD-SHIP-UNPAID-UI").get_data(as_text=True)
    assert "status akhir" not in html.lower()
    assert "pembayaran berstatus" in html.lower()
    assert "Disetujui" in html


def test_alembic_single_head_includes_courier_migration():
    cfg = Config()
    migrations_dir = os.path.abspath(
        os.path.join(os.path.dirname(__file__), "../../migrations")
    )
    cfg.set_main_option("script_location", migrations_dir)
    script = ScriptDirectory.from_config(cfg)
    heads = script.get_heads()
    assert heads == ["d5e8f2a19c04"]
    rev = script.get_revision("d5e8f2a19c04")
    assert rev.down_revision == "c4f1d8a92e03"
