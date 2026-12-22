import os
import sys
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
from app.models import User, Product
from app.routes import register_blueprints


@pytest.fixture
def catalog_app():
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
            name="Admin Uji",
            email="admin@example.com",
            phone="081234567890",
            password_hash=generate_password_hash("AdminPass123"),
            role="Admin",
            status="Aktif",
        )
        p_aks = Product(
            sku="ITC-0001",
            name="MikroTik RB4011iGS+RM",
            category="Aksesori",
            brand="MikroTik",
            price_num=Decimal("3450000"),
            stock=15,
            description="Router jaringan",
            is_active=True,
        )
        p_lap = Product(
            sku="ITC-0002",
            name="Ubiquiti UniFi Switch 24 PoE",
            category="Laptop",
            brand="Ubiquiti",
            price_num=Decimal("6800000"),
            stock=7,
            description="Switch gigabit",
            is_active=True,
        )
        p_pct = Product(
            sku="SKU-PCT-99",
            name="Kabel 50% Aksesori",
            category="Aksesori",
            brand="Anker",
            price_num=Decimal("100000"),
            stock=5,
            description="Kabel uji wildcard",
            is_active=True,
        )
        db.session.add_all([admin, p_aks, p_lap, p_pct])
        db.session.commit()
        admin_id = admin.id

    test_app.config["TEST_ADMIN_ID"] = admin_id
    yield test_app

    limiter.enabled = prev_enabled
    with test_app.app_context():
        db.session.remove()
        db.drop_all()


def test_category_filter_aksesori(catalog_app):
    client = catalog_app.test_client()
    res = client.get("/home?category=Aksesori")
    html = res.get_data(as_text=True)

    assert res.status_code == 200
    assert "MikroTik RB4011iGS+RM" in html
    assert "Ubiquiti UniFi Switch 24 PoE" not in html


@pytest.mark.parametrize("query", ["aksesori", "aksesoris", "aksessori", "AKSESORIS"])
def test_search_aksesoris_variants_match_aksesori(catalog_app, query):
    client = catalog_app.test_client()
    res = client.get(f"/home?q={query}")
    html = res.get_data(as_text=True)

    assert res.status_code == 200
    assert "MikroTik RB4011iGS+RM" in html
    assert "Ubiquiti UniFi Switch 24 PoE" not in html


def test_search_aksesoris_preserves_ilike_escaping(catalog_app):
    client = catalog_app.test_client()
    res = client.get("/home?q=50%25%20aksesoris")
    html = res.get_data(as_text=True)

    assert res.status_code == 200
    assert "Kabel 50% Aksesori" in html
    assert "MikroTik RB4011iGS+RM" not in html


def test_admin_products_uses_aksesori_consistently(catalog_app):
    client = catalog_app.test_client()
    with client.session_transaction() as sess:
        sess["user_id"] = catalog_app.config["TEST_ADMIN_ID"]
        sess["role"] = "Admin"

    res = client.get("/admin/products?category=Aksesori&edit=1")
    html = res.get_data(as_text=True)

    assert res.status_code == 200
    assert "MikroTik RB4011iGS+RM" in html
    assert "Ubiquiti UniFi Switch 24 PoE" not in html
    assert "Aksessori" not in html
    assert '<option value="Aksesori"' in html
