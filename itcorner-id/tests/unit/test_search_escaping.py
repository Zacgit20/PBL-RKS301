import os
import sys
from datetime import datetime, timezone
from decimal import Decimal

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

from app.extensions import db, limiter
from app.models import User, Product, Order, Payment
from app.routes import register_blueprints
from app.utils import escape_ilike_pattern


@pytest.fixture
def search_app():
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
    )

    db.init_app(test_app)
    CSRFProtect(test_app)
    prev_enabled = limiter.enabled
    limiter.enabled = False
    register_blueprints(test_app)

    with test_app.app_context():
        db.create_all()
        admin = User(
            name="Admin Search",
            email="admin@example.com",
            phone="081234567890",
            password_hash=generate_password_hash("AdminPass123"),
            role="Admin",
            status="Aktif",
        )
        cust_plain = User(
            name="Budi Santoso",
            email="budi@example.com",
            phone="081234567891",
            password_hash=generate_password_hash("CustPass123"),
            role="Pelanggan",
            status="Aktif",
        )
        cust_special = User(
            name="User_Special%Name\\1",
            email="special_user@example.com",
            phone="081234567892",
            password_hash=generate_password_hash("CustPass123"),
            role="Pelanggan",
            status="Aktif",
        )
        db.session.add_all([admin, cust_plain, cust_special])
        db.session.flush()

        p_normal = Product(
            sku="SKU-NORM-01",
            name="Laptop Vivobook Pro",
            category="Laptop",
            brand="ASUS",
            price_num=Decimal("10000000"),
            stock=5,
            description="Laptop kerja cepat",
            is_active=True,
        )
        p_percent = Product(
            sku="SKU-PCT-02",
            name="Promo Diskon 50% Kabel",
            category="Aksesori",
            brand="Logitech",
            price_num=Decimal("100000"),
            stock=10,
            description="Kabel USB awet",
            is_active=True,
        )
        p_under = Product(
            sku="SKU-UND-03",
            name="Mouse_Wireless_X",
            category="Aksesori",
            brand="Logitech",
            price_num=Decimal("200000"),
            stock=8,
            description="Mouse kantor",
            is_active=True,
        )
        p_slash = Product(
            sku="SKU-SLS-04",
            name="Adapter\\USB-C",
            category="Aksesori",
            brand="Anker",
            price_num=Decimal("150000"),
            stock=4,
            description="Adapter port",
            is_active=True,
        )
        db.session.add_all([p_normal, p_percent, p_under, p_slash])
        db.session.flush()

        o1 = Order(
            id="ORD-NORM-001",
            user_id=cust_plain.id,
            total_amount=Decimal("100000"),
            shipping_fee=Decimal("0"),
            status="Menunggu Pembayaran",
            recipient_name="Budi",
            recipient_phone="081234567891",
            shipping_address="Jl. A",
            province="DKI",
            city="Jakarta",
            district="Selatan",
            postal_code="12110",
        )
        o2 = Order(
            id="ORD_SPEC%002",
            user_id=cust_special.id,
            total_amount=Decimal("200000"),
            shipping_fee=Decimal("0"),
            status="Menunggu Pembayaran",
            recipient_name="Special",
            recipient_phone="081234567892",
            shipping_address="Jl. B",
            province="DKI",
            city="Jakarta",
            district="Selatan",
            postal_code="12110",
        )
        db.session.add_all([o1, o2])
        db.session.flush()

        pay1 = Payment(
            id="PAY-NORM-001",
            user_id=cust_plain.id,
            order_id=o1.id,
            amount_num=Decimal("100000"),
            method="Transfer BCA",
            status="Menunggu Approval",
            payment_date=datetime.now(timezone.utc),
        )
        pay2 = Payment(
            id="PAY_SPEC%002",
            user_id=cust_special.id,
            order_id=o2.id,
            amount_num=Decimal("200000"),
            method="Transfer BCA",
            status="Menunggu Approval",
            payment_date=datetime.now(timezone.utc),
        )
        db.session.add_all([pay1, pay2])
        db.session.commit()

    yield test_app

    with test_app.app_context():
        db.session.remove()
        db.drop_all()
    limiter.enabled = prev_enabled


def test_escape_ilike_pattern_helper():
    assert escape_ilike_pattern("laptop") == "%laptop%"
    assert escape_ilike_pattern("50%") == "%50\\%%"
    assert escape_ilike_pattern("a_b") == "%a\\_b%"
    assert escape_ilike_pattern("c\\d") == "%c\\\\d%"
    assert escape_ilike_pattern("\\%_") == "%\\\\\\%\\_%"


def test_public_catalog_search_escaping_and_length_limit(search_app):
    c = search_app.test_client()

    # Normal search
    r_norm = c.get("/?q=Vivobook")
    assert r_norm.status_code == 200
    html_norm = r_norm.get_data(as_text=True)
    assert "Laptop Vivobook Pro" in html_norm
    assert "Mouse_Wireless_X" not in html_norm

    # '%' must match ONLY literal '%', not all products
    r_pct = c.get("/?q=%25")
    assert r_pct.status_code == 200
    html_pct = r_pct.get_data(as_text=True)
    assert "Promo Diskon 50% Kabel" in html_pct
    assert "Laptop Vivobook Pro" not in html_pct

    # '_' must match ONLY literal '_', not arbitrary single characters
    r_und = c.get("/?q=_")
    assert r_und.status_code == 200
    html_und = r_und.get_data(as_text=True)
    assert "Mouse_Wireless_X" in html_und
    assert "Laptop Vivobook Pro" not in html_und

    # '\' must match ONLY literal '\'
    r_sls = c.get("/?q=%5C")
    assert r_sls.status_code == 200
    html_sls = r_sls.get_data(as_text=True)
    assert "Adapter\\USB-C" in html_sls
    assert "Laptop Vivobook Pro" not in html_sls

    # Query > 100 chars is capped cleanly to 100 chars in search_query
    long_q = "X" * 150
    r_long = c.get(f"/?q={long_q}")
    assert r_long.status_code == 200
    html_long = r_long.get_data(as_text=True)
    assert f'<strong class="text-slate-800">{"X" * 100}</strong>' in html_long


def test_admin_search_escaping_and_length_limit(search_app):
    c = search_app.test_client()
    with search_app.app_context():
        admin_id = User.query.filter_by(email="admin@example.com").first().id
    with c.session_transaction() as sess:
        sess["user_id"] = admin_id
        sess["role"] = "Admin"

    # 1. Admin products search
    r_prod = c.get("/admin/products?q=%25")
    assert r_prod.status_code == 200
    assert "Promo Diskon 50% Kabel" in r_prod.get_data(as_text=True)
    assert "Laptop Vivobook Pro" not in r_prod.get_data(as_text=True)

    # 2. Admin users search ('%' and '_' literal + length limit)
    r_usr = c.get("/admin/users?q=%25")
    assert r_usr.status_code == 200
    html_usr = r_usr.get_data(as_text=True)
    assert "special_user@example.com" in html_usr
    assert "budi@example.com" not in html_usr

    r_usr_long = c.get(f"/admin/users?q={'Z' * 140}")
    assert r_usr_long.status_code == 200
    assert ("Z" * 101) not in r_usr_long.get_data(as_text=True)

    # 3. Admin payments search ('%' literal + length limit)
    r_pay = c.get("/admin/payments?q=%25")
    assert r_pay.status_code == 200
    html_pay = r_pay.get_data(as_text=True)
    assert "PAY_SPEC%002" in html_pay
    assert "PAY-NORM-001" not in html_pay

    r_pay_long = c.get(f"/admin/payments?q={'Y' * 140}")
    assert r_pay_long.status_code == 200
    assert ("Y" * 101) not in r_pay_long.get_data(as_text=True)
