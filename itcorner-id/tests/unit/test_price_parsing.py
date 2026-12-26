import os
import sys
from decimal import Decimal, InvalidOperation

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
from app.models import Product, User
from app.routes import register_blueprints
from app.routes.admin import parse_idr_price


@pytest.mark.parametrize(
    "raw_price,expected",
    [
        ("3450000", Decimal("3450000")),
        ("3450000.00", Decimal("3450000")),
        ("3.450.000", Decimal("3450000")),
        ("Rp3.450.000", Decimal("3450000")),
        ("Rp 3.450.000", Decimal("3450000")),
        ("rp 3.450.000", Decimal("3450000")),
        ("3.450.000,00", Decimal("3450000")),
        ("3450000,50", Decimal("3450000.50")),
    ],
)
def test_parse_idr_price_valid_formats(raw_price, expected):
    assert parse_idr_price(raw_price) == expected


@pytest.mark.parametrize(
    "invalid_price",
    [
        "",
        "   ",
        "Rp ",
        "0",
        "0.00",
        "-3450000",
        "-100",
        "abc",
        "3.45.00",
        "3450000.1234",
        "3,450,000",
    ],
)
def test_parse_idr_price_invalid_or_nonpositive(invalid_price):
    with pytest.raises(InvalidOperation):
        parse_idr_price(invalid_price)


@pytest.fixture
def admin_app():
    test_app = Flask(
        __name__,
        template_folder=os.path.abspath(
            os.path.join(os.path.dirname(__file__), "../../app/templates")
        ),
        static_folder=os.path.abspath(
            os.path.join(os.path.dirname(__file__), "../../app/static")
        ),
    )
    test_app.config["SECRET_KEY"] = "unit-test-secret"
    test_app.config["SQLALCHEMY_DATABASE_URI"] = "sqlite:///:memory:"
    test_app.config["SQLALCHEMY_TRACK_MODIFICATIONS"] = False
    test_app.config["WTF_CSRF_ENABLED"] = False
    test_app.config["TESTING"] = True
    test_app.config["RATELIMIT_ENABLED"] = False

    db.init_app(test_app)
    CSRFProtect(test_app)
    limiter.init_app(test_app)
    register_blueprints(test_app)

    with test_app.app_context():
        db.create_all()
        admin_user = User(
            name="Admin Test",
            email="admin-price@test.local",
            password_hash=generate_password_hash("AdminPass123!"),
            role="Admin",
            status="Aktif",
        )
        db.session.add(admin_user)
        db.session.commit()
        yield test_app
        db.session.remove()
        db.drop_all()


def test_admin_add_and_edit_product_preserves_price(admin_app):
    client = admin_app.test_client()
    with admin_app.app_context():
        admin = User.query.filter_by(role="Admin").first()
        admin_id = admin.id

    with client.session_transaction() as sess:
        sess["user_id"] = admin_id
        sess["role"] = "Admin"

    # 1. Tambah produk baru
    resp_add = client.post(
        "/admin/product/save",
        data={
            "name": "MikroTik RB4011 Test",
            "category": "Networking",
            "brand": "MikroTik",
            "price": "Rp 3.450.000",
            "stock": "15",
            "description": "Router uji",
            "specs": "10x GbE",
        },
        follow_redirects=False,
    )
    assert resp_add.status_code == 302

    with admin_app.app_context():
        product = Product.query.filter_by(name="MikroTik RB4011 Test").first()
        assert product is not None
        assert product.price_num == Decimal("3450000.00")
        pid = product.id

    # 2. Render form edit: pastikan input harga tampil tanpa .00
    resp_edit_page = client.get(f"/admin/products?edit={pid}")
    assert resp_edit_page.status_code == 200
    html = resp_edit_page.get_data(as_text=True)
    assert 'value="3450000"' in html
    assert 'value="3450000.00"' not in html

    # 3. Simpan ulang (simulasi edit dengan 3450000.00 dan 3450000)
    for submitted_price in ("3450000.00", "3450000"):
        resp_save = client.post(
            "/admin/product/save",
            data={
                "product_id": str(pid),
                "name": "MikroTik RB4011 Test",
                "category": "Networking",
                "brand": "MikroTik",
                "price": submitted_price,
                "stock": "15",
                "description": "Router uji",
                "specs": "10x GbE",
            },
            follow_redirects=False,
        )
        assert resp_save.status_code == 302

        with admin_app.app_context():
            refreshed = db.session.get(Product, pid)
            assert refreshed.price_num == Decimal("3450000.00")


def test_admin_save_product_invalid_image_redirects_safely_no_500(admin_app):
    from io import BytesIO

    client = admin_app.test_client()
    with admin_app.app_context():
        admin = User.query.filter_by(role="Admin").first()
        admin_id = admin.id

    with client.session_transaction() as sess:
        sess["user_id"] = admin_id
        sess["role"] = "Admin"

    resp = client.post(
        "/admin/product/save",
        data={
            "name": "Router Invalid Image Test",
            "category": "Networking",
            "brand": "MikroTik",
            "price": "1500000",
            "stock": "5",
            "description": "Uji error redirect",
            "specs": "Specs",
            "image_file": (BytesIO(b"not-a-valid-image"), "bad.png"),
        },
        content_type="multipart/form-data",
        follow_redirects=False,
    )
    assert resp.status_code == 302
    assert resp.headers["Location"].endswith("/admin/products")


def test_safe_excel_text_sanitizes_formula_and_whitespace_prefixes():
    from app.routes.admin import _safe_excel_text

    assert _safe_excel_text("=1+1") == "'=1+1"
    assert _safe_excel_text(" =1+1") == "' =1+1"
    assert _safe_excel_text("\t=1+1") == "'\t=1+1"
    assert _safe_excel_text("\r+1") == "'\r+1"
    assert _safe_excel_text("\n@SUM(A1)") == "'\n@SUM(A1)"
    assert _safe_excel_text("\tplain") == "'\tplain"
    assert _safe_excel_text("t=normal text") == "t=normal text"
