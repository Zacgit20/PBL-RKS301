import os
import re
import sys
from datetime import datetime, timedelta, timezone
from decimal import Decimal

import pytest
from flask import Flask
from werkzeug.security import generate_password_hash

sys.path.insert(
    0,
    os.path.abspath(os.path.join(os.path.dirname(__file__), "../..")),
)

os.environ.setdefault("FLASK_SECRET_KEY", "unit-test-secret-key-not-for-prod")
os.environ.setdefault("DB_PASSWORD", "unit-test-db-pass")
os.environ.setdefault("REDIS_PASSWORD", "unit-test-redis-pass")

from app.extensions import csrf, db, limiter, mail
from app.models import Order, OrderItem, Payment, Product, User, UserAddress
from app.routes import register_blueprints


ROOT_DIR = os.path.abspath(os.path.join(os.path.dirname(__file__), "../.."))
TEMPLATES_DIR = os.path.join(ROOT_DIR, "app", "templates")
CSS_OUTPUT_PATH = os.path.join(ROOT_DIR, "app", "static", "css", "tailwind.css")


@pytest.fixture
def tailwind_app():
    test_app = Flask(
        __name__,
        template_folder=TEMPLATES_DIR,
        static_folder=os.path.join(ROOT_DIR, "app", "static"),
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
        MIDTRANS_SERVER_KEY="SB-Mid-server-UNITTEST-ONLY-KEY",
        MIDTRANS_CLIENT_KEY="SB-Mid-client-UNITTEST-ONLY-KEY",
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
            name="Customer Tailwind",
            email="cust.tw@example.com",
            phone="081234567890",
            password_hash=generate_password_hash("Password123!"),
            role="Pelanggan",
            status="Aktif",
        )
        admin = User(
            name="Admin Tailwind",
            email="admin.tw@example.com",
            phone="081234567899",
            password_hash=generate_password_hash("AdminPass123!"),
            role="Admin",
            status="Aktif",
        )
        prod = Product(
            sku="TW-01",
            name="Laptop Tailwind Uji",
            category="Laptop",
            brand="ThinkPad",
            price_num=Decimal("1000000.00"),
            stock=10,
            is_active=True,
        )
        db.session.add_all([cust, admin, prod])
        db.session.flush()

        addr = UserAddress(
            user_id=cust.id,
            label="Rumah",
            recipient_name=cust.name,
            recipient_phone=cust.phone,
            address="Jl. Static CSS No. 1",
            province="Kepulauan Riau",
            city="Batam",
            district="Batam Kota",
            postal_code="29461",
            is_default=True,
        )
        now = datetime.now(timezone.utc).replace(tzinfo=None)
        yesterday = now - timedelta(days=1)
        two_days_ago = now - timedelta(days=2)

        o1 = Order(
            id="ORD-TW-MAX",
            user_id=cust.id,
            total_amount=Decimal("1600000.00"),
            shipping_fee=Decimal("0.00"),
            status="Selesai",
            recipient_name=cust.name,
            recipient_phone=cust.phone,
            shipping_address="Jl. Static CSS No. 1",
            province="Kepulauan Riau",
            city="Batam",
            district="Batam Kota",
            postal_code="29461",
        )
        o2 = Order(
            id="ORD-TW-MID",
            user_id=cust.id,
            total_amount=Decimal("700000.00"),
            shipping_fee=Decimal("0.00"),
            status="Selesai",
            recipient_name=cust.name,
            recipient_phone=cust.phone,
            shipping_address="Jl. Static CSS No. 1",
            province="Kepulauan Riau",
            city="Batam",
            district="Batam Kota",
            postal_code="29461",
        )
        o3 = Order(
            id="ORD-TW-TINY",
            user_id=cust.id,
            total_amount=Decimal("10000.00"),
            shipping_fee=Decimal("0.00"),
            status="Selesai",
            recipient_name=cust.name,
            recipient_phone=cust.phone,
            shipping_address="Jl. Static CSS No. 1",
            province="Kepulauan Riau",
            city="Batam",
            district="Batam Kota",
            postal_code="29461",
        )
        db.session.add_all([addr, o1, o2, o3])
        db.session.flush()

        for ord_obj in (o1, o2, o3):
            db.session.add(
                OrderItem(
                    order_id=ord_obj.id,
                    product_id=prod.id,
                    quantity=1,
                    price_at_purchase=prod.price_num,
                )
            )

        db.session.add_all([
            Payment(
                id="PAY-TW-MAX",
                user_id=cust.id,
                order_id="ORD-TW-MAX",
                amount_num=Decimal("1600000.00"),
                method="Transfer BCA",
                status="Disetujui",
                payment_date=now,
            ),
            Payment(
                id="PAY-TW-MID",
                user_id=cust.id,
                order_id="ORD-TW-MID",
                amount_num=Decimal("700000.00"),
                method="Transfer BCA",
                status="Disetujui",
                payment_date=yesterday,
            ),
            Payment(
                id="PAY-TW-TINY",
                user_id=cust.id,
                order_id="ORD-TW-TINY",
                amount_num=Decimal("10000.00"),
                method="Transfer BCA",
                status="Disetujui",
                payment_date=two_days_ago,
            ),
        ])
        db.session.commit()

    yield test_app

    with test_app.app_context():
        db.session.remove()
        db.drop_all()
    limiter.enabled = prev_enabled


def test_source_templates_have_no_cdn_inline_style_or_node_artifacts():
    """Seluruh template bebas Play CDN & inline style, tidak ada node_modules/package.json, dan tailwind.css lengkap."""
    assert not os.path.exists(os.path.join(ROOT_DIR, "package.json"))
    assert not os.path.exists(os.path.join(ROOT_DIR, "node_modules"))
    assert os.path.isfile(CSS_OUTPUT_PATH)

    with open(CSS_OUTPUT_PATH, "r", encoding="utf-8") as fh:
        css = fh.read()

    assert len(css) > 10000
    for pct in (0, 8, 44, 50, 100):
        assert f".h-\\[{pct}\\%\\]" in css
    for cls in (".opacity-50", ".cursor-not-allowed", ".bg-blue-50\\/50", ".hidden"):
        assert cls in css

    for dirpath, _, filenames in os.walk(TEMPLATES_DIR):
        for name in filenames:
            if not name.endswith(".html"):
                continue
            path = os.path.join(dirpath, name)
            with open(path, "r", encoding="utf-8") as fh:
                content = fh.read()
            assert "cdn.tailwindcss.com" not in content, path
            assert not re.search(r"<style\b", content, re.IGNORECASE), path
            assert not re.search(r"\bstyle\s*=", content, re.IGNORECASE), path
            assert content.count("css/tailwind.css") <= 1, path


def test_static_css_and_all_pages_render_without_cdn_or_duplicate_links(tailwind_app):
    """Seluruh halaman publik, customer, dan admin memuat tailwind.css sekali dan CSS lokal HTTP 200."""
    client = tailwind_app.test_client()

    css_res = client.get("/static/css/tailwind.css")
    assert css_res.status_code == 200
    assert "text/css" in css_res.content_type

    verify_css = client.get("/static/verify_activation.css")
    assert verify_css.status_code == 200

    for path in ("/", "/home", "/login", "/register", "/forgot_password", "/request-activation", "/detail/1", "/cart"):
        res = client.get(path)
        assert res.status_code == 200, path
        html = res.get_data(as_text=True)
        assert "cdn.tailwindcss.com" not in html, path
        assert html.count("/static/css/tailwind.css") == 1, path

    with tailwind_app.app_context():
        cust = User.query.filter_by(email="cust.tw@example.com").first()
        admin = User.query.filter_by(email="admin.tw@example.com").first()
        prod = Product.query.first()
        cust_info = (cust.id, cust.name, cust.role)
        admin_info = (admin.id, admin.name, admin.role)
        prod_id = prod.id

    with client.session_transaction() as sess:
        sess["user_id"], sess["user_name"], sess["role"] = cust_info
        sess["cart"] = [{"product_id": prod_id, "quantity": 1}]

    for path in ("/checkout", "/orders", "/orders/ORD-TW-MAX", "/profile", "/addresses"):
        res = client.get(path)
        assert res.status_code == 200, path
        html = res.get_data(as_text=True)
        assert "cdn.tailwindcss.com" not in html, path
        assert html.count("/static/css/tailwind.css") == 1, path

    with client.session_transaction() as sess:
        sess["user_id"], sess["user_name"], sess["role"] = admin_info

    for path in (
        "/admin/dashboard",
        "/admin/products",
        "/admin/users",
        "/admin/payments",
        "/admin/orders",
        "/admin/cancellations",
        "/admin/reports",
        "/admin/activation-requests",
    ):
        res = client.get(path)
        assert res.status_code == 200, path
        html = res.get_data(as_text=True)
        assert "cdn.tailwindcss.com" not in html, path
        assert html.count("/static/css/tailwind.css") == 1, path


def test_admin_dashboard_chart_heights_normalized_integer_0_to_100(tailwind_app, monkeypatch):
    """Grafik omzet dashboard menghasilkan class integer h-[0%]..h-[100%] yang valid tanpa inline style."""
    from datetime import date
    from types import SimpleNamespace
    import app.routes.admin as admin_routes

    today = date.today()
    sample_rows = [
        SimpleNamespace(tanggal=today, omzet=Decimal("1600000.00")),
        SimpleNamespace(tanggal=today - timedelta(days=1), omzet=Decimal("700000.00")),
        SimpleNamespace(tanggal=today - timedelta(days=2), omzet=Decimal("10000.00")),
    ]

    orig_query = admin_routes.db.session.query

    class _QueryWrapper:
        def __init__(self, inner):
            self._inner = inner

        def join(self, *args, **kwargs):
            self._inner = self._inner.join(*args, **kwargs)
            return self

        def filter(self, *args, **kwargs):
            self._inner = self._inner.filter(*args, **kwargs)
            return self

        def group_by(self, *args, **kwargs):
            self._inner = self._inner.group_by(*args, **kwargs)
            return self

        def order_by(self, *args, **kwargs):
            self._inner = self._inner.order_by(*args, **kwargs)
            return self

        def all(self):
            return sample_rows

    def _patched_query(*entities, **kwargs):
        q = orig_query(*entities, **kwargs)
        if entities and getattr(entities[0], "key", None) == "tanggal":
            return _QueryWrapper(q)
        return q

    monkeypatch.setattr(admin_routes.db.session, "query", _patched_query)

    client = tailwind_app.test_client()
    with tailwind_app.app_context():
        admin = User.query.filter_by(email="admin.tw@example.com").first()
        admin_info = (admin.id, admin.name, admin.role)

    with client.session_transaction() as sess:
        sess["user_id"], sess["user_name"], sess["role"] = admin_info

    res = client.get("/admin/dashboard")
    assert res.status_code == 200
    html = res.get_data(as_text=True)

    # 1.600.000 -> 100%, 700.000/1.600.000*100=43.75 -> 44%, 10.000/1.600.000*100=0.625 -> min 8%, hari kosong -> 0%
    assert "h-[100%]" in html
    assert "h-[44%]" in html
    assert "h-[8%]" in html
    assert "h-[0%]" in html
    assert not re.search(r"h-\[\d+\.\d+%\]", html)
    assert not re.search(r"\bstyle\s*=", html, re.IGNORECASE)
