import hashlib
import io
import logging
import os
import re
import sys
import tempfile
from datetime import timedelta
from decimal import Decimal

import pytest
from flask import Flask, session
from PIL import Image
from werkzeug.security import generate_password_hash

sys.path.insert(
    0,
    os.path.abspath(os.path.join(os.path.dirname(__file__), "../..")),
)

os.environ.setdefault("FLASK_SECRET_KEY", "unit-test-secret-key-not-for-prod")
os.environ.setdefault("DB_PASSWORD", "unit-test-db-pass")
os.environ.setdefault("REDIS_PASSWORD", "unit-test-redis-pass")

from app.app import app as prod_app, register_error_handlers
from app.extensions import csrf, db, limiter, mail
from app.models import Order, OrderItem, Payment, Product, ProductReview, User
from app.routes import register_blueprints
from app.routes.auth import _login_email_key


def _make_png_bytes():
    buf = io.BytesIO()
    Image.new("RGB", (32, 32), color=(37, 99, 235)).save(buf, format="PNG")
    buf.seek(0)
    return buf


def _build_test_app(tmpdir=None, csrf_enabled=False, enable_limiter=False):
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
        PERMANENT_SESSION_LIFETIME=prod_app.config["PERMANENT_SESSION_LIFETIME"],
    )
    if tmpdir is not None:
        test_app.config["PROFILE_UPLOAD_FOLDER"] = tmpdir

    db.init_app(test_app)
    csrf.init_app(test_app)
    mail.init_app(test_app)
    limiter.enabled = enable_limiter
    if enable_limiter:
        limiter.init_app(test_app)
    register_blueprints(test_app)
    register_error_handlers(test_app)
    return test_app


@pytest.fixture
def hardening_app():
    prev_enabled = limiter.enabled
    with tempfile.TemporaryDirectory() as tmpdir:
        test_app = _build_test_app(tmpdir=tmpdir, csrf_enabled=False, enable_limiter=False)
        with test_app.app_context():
            db.create_all()
            admin = User(
                name="Admin Hardening",
                email="admin.hardening@example.com",
                phone="081234567890",
                password_hash=generate_password_hash("AdminPass123!"),
                role="Admin",
                status="Aktif",
            )
            customer = User(
                name="Customer Hardening",
                email="cust.hardening@example.com",
                phone="081234567891",
                password_hash=generate_password_hash("CustPass123!"),
                role="Pelanggan",
                status="Aktif",
            )
            second_customer = User(
                name="Second Customer",
                email="second.hardening@example.com",
                phone="081234567892",
                password_hash=generate_password_hash("SecondPass123!"),
                role="Pelanggan",
                status="Aktif",
            )
            db.session.add_all([admin, customer, second_customer])
            db.session.commit()

        yield test_app

        with test_app.app_context():
            db.session.remove()
            db.drop_all()
        limiter.enabled = prev_enabled


def _login_session(client, user_id, email, name, role):
    with client.session_transaction() as sess:
        sess["user_id"] = user_id
        sess["email"] = email
        sess["user_name"] = name
        sess["role"] = role


def test_admin_dashboard_counts_only_active_products(hardening_app):
    """Kartu Produk Aktif di dashboard admin hanya menghitung Product.is_active == True."""
    with hardening_app.app_context():
        p1 = Product(
            sku="ACT-01",
            name="Produk Aktif Satu",
            category="Laptop",
            price_num=Decimal("1000000"),
            stock=5,
            is_active=True,
        )
        p2 = Product(
            sku="ACT-02",
            name="Produk Aktif Dua",
            category="Monitor",
            price_num=Decimal("2000000"),
            stock=3,
            is_active=True,
        )
        p3 = Product(
            sku="INACT-01",
            name="Produk Nonaktif",
            category="Aksesori",
            price_num=Decimal("500000"),
            stock=10,
            is_active=False,
        )
        db.session.add_all([p1, p2, p3])
        db.session.commit()
        admin = User.query.filter_by(email="admin.hardening@example.com").first()
        admin_info = (admin.id, admin.email, admin.name, admin.role)

    client = hardening_app.test_client()
    _login_session(client, *admin_info)

    res = client.get("/admin/dashboard")
    assert res.status_code == 200
    html = res.get_data(as_text=True)
    match = re.search(
        r"Produk Aktif</p>\s*<p[^>]*>(\d+)</p>",
        html,
    )
    assert match is not None
    assert match.group(1) == "2"


def test_edit_product_review_rejects_cancelled_order_and_allows_completed_order(hardening_app):
    """Review untuk pesanan Dibatalkan tidak boleh diedit; pesanan valid tetap bisa diedit."""
    with hardening_app.app_context():
        customer = User.query.filter_by(email="cust.hardening@example.com").first()
        product = Product(
            sku="REV-01",
            name="Produk Review",
            category="Komponen",
            price_num=Decimal("1500000"),
            stock=8,
            is_active=True,
        )
        db.session.add(product)
        db.session.flush()

        cancelled_order = Order(
            id="ORD-CANCELLED-REV",
            user_id=customer.id,
            total_amount=Decimal("1500000"),
            shipping_fee=Decimal("0"),
            status="Dibatalkan",
            recipient_name="Customer",
            recipient_phone="081234567891",
            shipping_address="Jl. Uji 1",
            province="Kepulauan Riau",
            city="Batam",
            district="Batam Kota",
            postal_code="29461",
        )
        completed_order = Order(
            id="ORD-DONE-REV",
            user_id=customer.id,
            total_amount=Decimal("1500000"),
            shipping_fee=Decimal("0"),
            status="Selesai",
            recipient_name="Customer",
            recipient_phone="081234567891",
            shipping_address="Jl. Uji 1",
            province="Kepulauan Riau",
            city="Batam",
            district="Batam Kota",
            postal_code="29461",
        )
        db.session.add_all([cancelled_order, completed_order])
        db.session.flush()

        pay_cancelled = Payment(
            id="PAY-CANCELLED-REV",
            user_id=customer.id,
            order_id=cancelled_order.id,
            amount_num=Decimal("1500000"),
            method="Transfer BCA",
            status="Disetujui",
        )
        pay_completed = Payment(
            id="PAY-DONE-REV",
            user_id=customer.id,
            order_id=completed_order.id,
            amount_num=Decimal("1500000"),
            method="Transfer BCA",
            status="Disetujui",
        )
        item_cancelled = OrderItem(
            order_id=cancelled_order.id,
            product_id=product.id,
            quantity=1,
            price_at_purchase=Decimal("1500000"),
        )
        item_completed = OrderItem(
            order_id=completed_order.id,
            product_id=product.id,
            quantity=1,
            price_at_purchase=Decimal("1500000"),
        )
        db.session.add_all([pay_cancelled, pay_completed, item_cancelled, item_completed])
        db.session.flush()

        rev_cancelled = ProductReview(
            order_item_id=item_cancelled.id,
            user_id=customer.id,
            rating=5,
            comment="Komentar awal sebelum dibatalkan",
        )
        rev_completed = ProductReview(
            order_item_id=item_completed.id,
            user_id=customer.id,
            rating=4,
            comment="Komentar awal pesanan selesai",
        )
        db.session.add_all([rev_cancelled, rev_completed])
        db.session.commit()

        cust_info = (customer.id, customer.email, customer.name, customer.role)
        prod_id = product.id
        rev_cancelled_id = rev_cancelled.id
        rev_completed_id = rev_completed.id

    client = hardening_app.test_client()
    _login_session(client, *cust_info)

    # Pesanan Dibatalkan tidak boleh diedit
    res_blocked = client.post(
        f"/detail/{prod_id}/review/{rev_cancelled_id}/edit",
        data={"rating": "1", "comment": "Ubah komentar terlarang"},
        follow_redirects=True,
    )
    assert res_blocked.status_code == 200
    assert "Ulasan tidak ditemukan atau Anda tidak memiliki akses." in res_blocked.get_data(as_text=True)

    with hardening_app.app_context():
        unchanged = db.session.get(ProductReview, rev_cancelled_id)
        assert unchanged.rating == 5
        assert unchanged.comment == "Komentar awal sebelum dibatalkan"

    # Pesanan Selesai tetap bisa diedit
    res_ok = client.post(
        f"/detail/{prod_id}/review/{rev_completed_id}/edit",
        data={"rating": "5", "comment": "Komentar diperbarui"},
        follow_redirects=True,
    )
    assert res_ok.status_code == 200
    assert "Ulasan berhasil diperbarui." in res_ok.get_data(as_text=True)

    with hardening_app.app_context():
        updated = db.session.get(ProductReview, rev_completed_id)
        assert updated.rating == 5
        assert updated.comment == "Komentar diperbarui"


def test_admin_sidebar_logout_uses_post_with_csrf():
    """Sidebar Admin memakai form POST + CSRF untuk logout dan menolak GET/tanpa CSRF."""
    prev_enabled = limiter.enabled
    csrf_app = _build_test_app(csrf_enabled=True, enable_limiter=False)
    try:
        with csrf_app.app_context():
            db.create_all()
            admin = User(
                name="Admin CSRF",
                email="admin.csrf@example.com",
                password_hash=generate_password_hash("AdminPass123!"),
                role="Admin",
                status="Aktif",
            )
            db.session.add(admin)
            db.session.commit()
            admin_id = admin.id

        client = csrf_app.test_client()
        with client.session_transaction() as sess:
            sess["user_id"] = admin_id
            sess["user_name"] = "Admin CSRF"
            sess["role"] = "Admin"

        dash = client.get("/admin/dashboard")
        assert dash.status_code == 200
        html = dash.get_data(as_text=True)

        assert '<form method="POST" action="/logout"' in html
        assert 'name="csrf_token"' in html
        assert 'href="/logout"' not in html

        token_match = re.search(
            r'<form method="POST" action="/logout"[^>]*>\s*<input type="hidden" name="csrf_token" value="([^"]+)"',
            html,
        )
        assert token_match is not None
        csrf_token = token_match.group(1)

        # GET /logout tidak diizinkan
        assert client.get("/logout").status_code == 405

        # POST /logout tanpa CSRF token ditolak 400
        no_csrf = client.post("/logout")
        assert no_csrf.status_code == 400
        with client.session_transaction() as sess:
            assert sess.get("user_id") == admin_id

        # POST /logout dengan CSRF token valid berhasil membersihkan sesi
        ok = client.post("/logout", data={"csrf_token": csrf_token})
        assert ok.status_code == 302
        with client.session_transaction() as sess:
            assert "user_id" not in sess
    finally:
        with csrf_app.app_context():
            db.session.remove()
            db.drop_all()
        limiter.enabled = prev_enabled


def test_rate_limits_register_checkout_profile_photo_and_login_per_email(caplog):
    """Verifikasi rate limit register, checkout, profile/photo, dan login 5/min per-email selaras Wazuh."""
    prev_enabled = limiter.enabled
    with tempfile.TemporaryDirectory() as tmpdir:
        rl_app = _build_test_app(tmpdir=tmpdir, csrf_enabled=False, enable_limiter=True)
        try:
            with rl_app.app_context():
                db.create_all()
                cust = User(
                    name="Rate Limit Cust",
                    email="rl.cust@example.com",
                    phone="081234567890",
                    password_hash=generate_password_hash("Password123!"),
                    role="Pelanggan",
                    status="Aktif",
                )
                product = Product(
                    sku="RL-01",
                    name="Produk Rate Limit",
                    category="Laptop",
                    price_num=Decimal("1000000"),
                    stock=10,
                    is_active=True,
                )
                db.session.add_all([cust, product])
                db.session.commit()
                cust_id = cust.id

            # 1. Normalisasi key login per-email menggunakan SHA-256 tanpa plaintext email
            with rl_app.test_request_context(
                "/login",
                method="POST",
                data={"email": "  Alice@Example.COM "},
            ):
                k1 = _login_email_key()
            with rl_app.test_request_context(
                "/login",
                method="POST",
                data={"email": "alice@example.com"},
            ):
                k2 = _login_email_key()
            expected_hash = hashlib.sha256(b"alice@example.com").hexdigest()
            assert k1 == k2 == f"login-email:{expected_hash}"
            assert "alice" not in k1

            client = rl_app.test_client()

            # 2a. 5 percobaan login gagal ke 1 email dari 1 IP menghasilkan 5 log LOGIN FAILED: (Rule 100102 Wazuh),
            # lalu percobaan ke-6 ditolak HTTP 429 dan mencatat RATE LIMIT EXCEEDED tanpa membocorkan kredensial.
            wazuh_ip = {"REMOTE_ADDR": "10.2.2.2"}
            secret_attempt = "WrongSecretPass999!"
            target_email = "rl.cust@example.com"
            with caplog.at_level(logging.WARNING):
                for _ in range(5):
                    r_fail = client.post(
                        "/login",
                        data={"email": target_email, "password": secret_attempt},
                        environ_base=wazuh_ip,
                    )
                    assert r_fail.status_code == 200

                login_failed_logs = [
                    rec for rec in caplog.records if "LOGIN FAILED:" in rec.getMessage()
                ]
                assert len(login_failed_logs) == 5

                caplog.clear()
                r_rl_blocked = client.post(
                    "/login",
                    data={"email": target_email, "password": secret_attempt},
                    environ_base=wazuh_ip,
                )
                assert r_rl_blocked.status_code == 429
                assert "Terlalu banyak percobaan login." in r_rl_blocked.get_data(as_text=True)

            rate_limit_logs = [
                rec.getMessage()
                for rec in caplog.records
                if "RATE LIMIT EXCEEDED:" in rec.getMessage()
            ]
            assert len(rate_limit_logs) == 1
            assert "endpoint=auth.login" in rate_limit_logs[0]
            assert "IP=10.2.2.2" in rate_limit_logs[0]
            assert secret_attempt not in caplog.text
            assert target_email not in caplog.text

            # 2b. Login per-email (5/min) lintas IP memblokir variasi alice pada percobaan ke-6,
            # namun tidak memblokir bob@example.com pada IP terpisah lain maupun shared IP dengan kuota IP tersedia.
            for idx, ip in enumerate(("10.1.0.1", "10.1.0.2", "10.1.0.3", "10.1.0.4", "10.1.0.5")):
                r_ip = client.post(
                    "/login",
                    data={"email": "alice@example.com", "password": "wrong"},
                    environ_base={"REMOTE_ADDR": ip},
                )
                assert r_ip.status_code == 200, idx

            shared_ip = {"REMOTE_ADDR": "10.9.9.9"}
            for variant in ("  ALICE@example.com ", "Alice@Example.com", "alice@example.com"):
                r_blocked = client.post(
                    "/login",
                    data={"email": variant, "password": "wrong"},
                    environ_base=shared_ip,
                )
                assert r_blocked.status_code == 429

            r_bob = client.post(
                "/login",
                data={"email": "bob@example.com", "password": "wrong"},
                environ_base=shared_ip,
            )
            assert r_bob.status_code == 200

            # Batas IP (5/min) tetap memblokir spray email berbeda pada IP yang sama
            spray_ip = {"REMOTE_ADDR": "10.8.8.8"}
            for i in range(5):
                assert client.post(
                    "/login",
                    data={"email": f"spray{i}@example.com", "password": "wrong"},
                    environ_base=spray_ip,
                ).status_code == 200
            assert client.post(
                "/login",
                data={"email": "spray5@example.com", "password": "wrong"},
                environ_base=spray_ip,
            ).status_code == 429

            # 3. Rate limit /register (5/min POST)
            reg_ip = {"REMOTE_ADDR": "10.7.7.7"}
            for _ in range(5):
                r_reg = client.post("/register", data={}, environ_base=reg_ip)
                assert r_reg.status_code == 200
            r_reg_blocked = client.post("/register", data={}, environ_base=reg_ip)
            assert r_reg_blocked.status_code == 429
            assert "Terlalu banyak percobaan pendaftaran." in r_reg_blocked.get_data(as_text=True)

            # 4. Rate limit /checkout (5/min POST) dan /profile/photo (5/min POST) -> HTTP 429 ramah, aman, & JSON AJAX
            with client.session_transaction() as sess:
                sess["user_id"] = cust_id
                sess["role"] = "Pelanggan"

            checkout_ip = {"REMOTE_ADDR": "10.6.6.6"}
            for _ in range(5):
                r_co = client.post("/checkout", data={}, environ_base=checkout_ip)
                assert r_co.status_code == 302

            caplog.clear()
            with caplog.at_level(logging.WARNING):
                r_co_blocked = client.post(
                    "/checkout?next=https://evil.example/phish",
                    data={"next": "https://evil.example/phish"},
                    headers={"Referer": "https://evil.example/ref"},
                    environ_base=checkout_ip,
                )
            assert r_co_blocked.status_code == 429
            co_html = r_co_blocked.get_data(as_text=True)
            assert "Terlalu banyak percobaan. Silakan coba beberapa saat lagi." in co_html
            assert 'href="/checkout"' in co_html
            assert "evil.example" not in co_html
            assert "Location" not in r_co_blocked.headers
            assert any(
                "RATE LIMIT EXCEEDED: endpoint=customer.checkout, IP=10.6.6.6" in r.getMessage()
                for r in caplog.records
            )

            r_co_json = client.post(
                "/checkout",
                headers={"Accept": "application/json"},
                environ_base=checkout_ip,
            )
            assert r_co_json.status_code == 429
            assert r_co_json.get_json() == {
                "error": "Terlalu banyak percobaan. Silakan coba beberapa saat lagi."
            }

            photo_ip = {"REMOTE_ADDR": "10.5.5.5"}
            for _ in range(5):
                r_ph = client.post(
                    "/profile/photo",
                    data={"profile_photo": (_make_png_bytes(), "avatar.png")},
                    content_type="multipart/form-data",
                    environ_base=photo_ip,
                )
                assert r_ph.status_code == 302

            caplog.clear()
            with caplog.at_level(logging.WARNING):
                r_ph_blocked = client.post(
                    "/profile/photo?next=https://evil.example/phish",
                    data={"profile_photo": (_make_png_bytes(), "avatar.png")},
                    content_type="multipart/form-data",
                    headers={"Referer": "https://evil.example/ref"},
                    environ_base=photo_ip,
                )
            assert r_ph_blocked.status_code == 429
            ph_html = r_ph_blocked.get_data(as_text=True)
            assert "Terlalu banyak percobaan. Silakan coba beberapa saat lagi." in ph_html
            assert 'href="/profile"' in ph_html
            assert "evil.example" not in ph_html
            assert "Location" not in r_ph_blocked.headers
            assert any(
                "RATE LIMIT EXCEEDED: endpoint=customer.upload_profile_photo, IP=10.5.5.5" in r.getMessage()
                for r in caplog.records
            )

            r_ph_ajax = client.post(
                "/profile/photo",
                headers={"X-Requested-With": "XMLHttpRequest"},
                environ_base=photo_ip,
            )
            assert r_ph_ajax.status_code == 429
            assert r_ph_ajax.get_json() == {
                "error": "Terlalu banyak percobaan. Silakan coba beberapa saat lagi."
            }
        finally:
            with rl_app.app_context():
                db.session.remove()
                db.drop_all()
            limiter.enabled = prev_enabled


def test_session_lifetime_12_hours_configured_and_applied_on_login(hardening_app):
    """PERMANENT_SESSION_LIFETIME adalah 12 jam dan session.permanent diaktifkan saat login."""
    assert prod_app.config["PERMANENT_SESSION_LIFETIME"] == timedelta(hours=12)

    client = hardening_app.test_client()

    # Kunjungan guest sebelum login tidak mengaktifkan session.permanent
    guest_res = client.get("/cart")
    assert guest_res.status_code == 200
    with client.session_transaction() as sess:
        assert sess.permanent is False

    # Login valid mengaktifkan session.permanent dan Max-Age=43200 (12 jam)
    res = client.post(
        "/login",
        data={"email": "cust.hardening@example.com", "password": "CustPass123!"},
        follow_redirects=False,
    )
    assert res.status_code == 302

    set_cookies = res.headers.getlist("Set-Cookie")
    session_cookies = [c for c in set_cookies if c.startswith("session=")]
    assert session_cookies
    assert "Expires=" in session_cookies[0]

    from email.utils import parsedate_to_datetime
    from datetime import datetime, timezone

    expires_str = session_cookies[0].split("Expires=", 1)[1].split(";", 1)[0].strip()
    expires_dt = parsedate_to_datetime(expires_str)
    delta_seconds = (expires_dt - datetime.now(timezone.utc)).total_seconds()
    assert 43100 <= delta_seconds <= 43260

    with client.session_transaction() as sess:
        assert sess.permanent is True
        assert sess["email"] == "cust.hardening@example.com"


def test_order_detail_auto_cancel_deadline_displays_wib_and_keeps_utc_backend(hardening_app):
    """Deadline auto-cancel 15 menit tampil dalam WIB sementara perhitungan backend tetap UTC."""
    from datetime import datetime, timezone
    from unittest.mock import patch
    from app.utils.cancellations import evaluate_cancellation_eligibility

    fixed_created_utc = datetime(2026, 12, 28, 12, 0, 0)
    fixed_now_utc = datetime(2026, 12, 28, 12, 5, 0)

    with hardening_app.app_context():
        customer = User.query.filter_by(email="cust.hardening@example.com").first()
        product = Product(
            sku="WIB-01",
            name="Produk Uji WIB",
            category="Laptop",
            price_num=Decimal("1000000"),
            stock=5,
            is_active=True,
        )
        db.session.add(product)
        db.session.flush()

        order = Order(
            id="ORD-WIB-TEST",
            user_id=customer.id,
            total_amount=Decimal("1000000"),
            shipping_fee=Decimal("0"),
            status="Menunggu Pembayaran",
            recipient_name="Customer",
            recipient_phone="081234567891",
            shipping_address="Jl. Uji WIB",
            province="Kepulauan Riau",
            city="Batam",
            district="Batam Kota",
            postal_code="29461",
            created_at=fixed_created_utc,
        )
        payment = Payment(
            id="PAY-WIB-TEST",
            user_id=customer.id,
            order_id=order.id,
            amount_num=Decimal("1000000"),
            method="Transfer BCA",
            status="Menunggu Pembayaran",
        )
        item = OrderItem(
            order_id=order.id,
            product_id=product.id,
            quantity=1,
            price_at_purchase=Decimal("1000000"),
        )
        db.session.add_all([order, payment, item])
        db.session.commit()

        # Backend tetap mengembalikan deadline UTC (12:00 + 15m = 12:15 UTC)
        elig = evaluate_cancellation_eligibility(order, payment=payment, now=fixed_now_utc)
        assert elig["mode"] == "auto"
        assert elig["deadline_at"] == datetime(2026, 12, 28, 12, 15, 0)
        cust_info = (customer.id, customer.email, customer.name, customer.role)

    client = hardening_app.test_client()
    _login_session(client, *cust_info)

    class _FixedDateTime(datetime):
        @classmethod
        def now(cls, tz=None):
            if tz is None:
                return fixed_now_utc
            return fixed_now_utc.replace(tzinfo=timezone.utc).astimezone(tz)

    with patch("app.utils.cancellations.datetime", _FixedDateTime):
        res = client.get("/orders/ORD-WIB-TEST")

    assert res.status_code == 200
    html = res.get_data(as_text=True)
    assert "28 Dec 2026, 19:15 WIB" in html
    assert "12:15 UTC" not in html


def test_footer_category_links_and_checkout_cart_breadcrumb_navigation(hardening_app):
    """Link kategori footer di base.html dan breadcrumb Keranjang di checkout.html mengarah ke route valid."""
    with hardening_app.app_context():
        customer = User.query.filter_by(email="cust.hardening@example.com").first()
        product = Product(
            sku="NAV-01",
            name="Produk Uji Navigasi",
            category="Laptop",
            price_num=Decimal("1000000"),
            stock=5,
            is_active=True,
        )
        db.session.add(product)
        db.session.commit()
        cust_info = (customer.id, customer.email, customer.name, customer.role)
        prod_id = product.id

    client = hardening_app.test_client()

    home_res = client.get("/")
    assert home_res.status_code == 200
    home_html = home_res.get_data(as_text=True)
    assert 'href="/home?category=Laptop"' in home_html
    assert 'href="/home?category=Monitor"' in home_html
    assert 'href="/home?category=Aksesori"' in home_html
    assert client.get("/home?category=Laptop").status_code == 200

    _login_session(client, *cust_info)
    with client.session_transaction() as sess:
        sess["cart"] = [{"product_id": prod_id, "quantity": 1}]

    co_res = client.get("/checkout")
    assert co_res.status_code == 200
    co_html = co_res.get_data(as_text=True)
    assert '<a href="/cart" class="hover:text-blue-600">Keranjang</a>' in co_html
    assert '<a href="#" class="hover:text-blue-600">Keranjang</a>' not in co_html
