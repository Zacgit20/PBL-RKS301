import os
import re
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
from app.routes.customer import merge_and_validate_cart


def _build_test_app(csrf_enabled=False):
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
    )

    db.init_app(test_app)
    CSRFProtect(test_app)
    limiter.enabled = False
    register_blueprints(test_app)

    with test_app.app_context():
        db.create_all()
        customer = User(
            name="Customer Uji",
            email="customer@example.com",
            phone="081234567891",
            password_hash=generate_password_hash("CustPass123!"),
            role="Pelanggan",
            status="Aktif",
        )
        p_active = Product(
            sku="ITC-GC-01",
            name="Mouse Logitech Uji",
            category="Aksesori",
            brand="Logitech",
            price_num=Decimal("250000"),
            stock=3,
            description="Mouse wireless",
            is_active=True,
        )
        p_zero = Product(
            sku="ITC-GC-02",
            name="Keyboard Habis",
            category="Aksesori",
            brand="Logitech",
            price_num=Decimal("500000"),
            stock=0,
            description="Stok nol",
            is_active=True,
        )
        p_inactive = Product(
            sku="ITC-GC-03",
            name="Monitor Nonaktif",
            category="Monitor",
            brand="LG",
            price_num=Decimal("1500000"),
            stock=5,
            description="Nonaktif",
            is_active=False,
        )
        db.session.add_all([customer, p_active, p_zero, p_inactive])
        db.session.commit()

    return test_app


@pytest.fixture
def guest_app():
    prev_enabled = limiter.enabled
    app = _build_test_app(csrf_enabled=False)
    yield app
    limiter.enabled = prev_enabled


@pytest.fixture
def csrf_app():
    prev_enabled = limiter.enabled
    app = _build_test_app(csrf_enabled=True)
    yield app
    limiter.enabled = prev_enabled


def _get_product_id(app, sku):
    with app.app_context():
        return Product.query.filter_by(sku=sku).first().id


def test_guest_add_view_update_remove_cart(guest_app):
    client = guest_app.test_client()
    pid = _get_product_id(guest_app, "ITC-GC-01")

    res_add = client.post(
        "/add-to-cart",
        data={"product_id": pid, "quantity": 1},
    )
    assert res_add.status_code == 200
    assert res_add.get_json()["cart_count"] == 1

    res_count = client.get("/cart-count")
    assert res_count.status_code == 200
    assert res_count.get_json()["cart_count"] == 1

    res_cart = client.get("/cart")
    assert res_cart.status_code == 200
    assert b"Mouse Logitech Uji" in res_cart.data
    assert b"250.000" in res_cart.data

    res_inc = client.post(
        "/update-cart",
        data={"product_id": pid, "action": "increase"},
    )
    assert res_inc.status_code == 200
    assert res_inc.get_json()["cart_count"] == 2

    res_dec = client.post(
        "/update-cart",
        data={"product_id": pid, "action": "decrease"},
    )
    assert res_dec.status_code == 200
    assert res_dec.get_json()["cart_count"] == 1

    res_rem = client.post("/remove-from-cart", data={"product_id": pid})
    assert res_rem.status_code == 200
    assert res_rem.get_json()["cart_count"] == 0


def test_guest_checkout_and_buy_now_require_login(guest_app):
    client = guest_app.test_client()
    pid = _get_product_id(guest_app, "ITC-GC-01")

    client.post("/add-to-cart", data={"product_id": pid, "quantity": 1})

    res_checkout = client.get("/checkout")
    assert res_checkout.status_code == 302
    assert "/login" in res_checkout.headers["Location"]

    res_buy_now = client.post(
        "/buy-now",
        data={"product_id": pid, "quantity": 1},
    )
    assert res_buy_now.status_code == 302
    assert "/login" in res_buy_now.headers["Location"]


def test_guest_login_merges_cart_without_losing_items(guest_app):
    client = guest_app.test_client()
    pid = _get_product_id(guest_app, "ITC-GC-01")

    res_add = client.post(
        "/add-to-cart",
        data={"product_id": pid, "quantity": 2},
    )
    assert res_add.status_code == 200

    res_login = client.post(
        "/login",
        data={
            "email": "customer@example.com",
            "password": "CustPass123!",
        },
    )
    assert res_login.status_code == 302

    with client.session_transaction() as sess:
        assert sess.get("user_id") is not None
        assert sess.get("cart") == [{"product_id": pid, "quantity": 2}]

    res_cart = client.get("/cart")
    assert res_cart.status_code == 200
    assert b"Mouse Logitech Uji" in res_cart.data


def test_guest_register_then_login_preserves_and_merges_cart(guest_app, monkeypatch):
    monkeypatch.setattr(
        "app.routes.auth.send_registration_email",
        lambda user: True,
    )
    client = guest_app.test_client()
    pid = _get_product_id(guest_app, "ITC-GC-01")

    client.post("/add-to-cart", data={"product_id": pid, "quantity": 1})

    res_reg = client.post(
        "/register",
        data={
            "fullname": "Guest Baru",
            "email": "guestbaru@example.com",
            "phone": "081234567899",
            "password": "PasswordKuat123!",
            "confirm_password": "PasswordKuat123!",
            "terms": "y",
        },
    )
    assert res_reg.status_code == 302
    assert "/login" in res_reg.headers["Location"]

    res_login = client.post(
        "/login",
        data={
            "email": "guestbaru@example.com",
            "password": "PasswordKuat123!",
        },
    )
    assert res_login.status_code == 302

    with client.session_transaction() as sess:
        assert sess.get("user_id") is not None
        assert sess.get("cart") == [{"product_id": pid, "quantity": 1}]


def test_merge_prevents_duplicates_and_caps_stock(guest_app):
    pid = _get_product_id(guest_app, "ITC-GC-01")  # stock = 3
    pid_inactive = _get_product_id(guest_app, "ITC-GC-03")

    with guest_app.app_context():
        merged, warnings = merge_and_validate_cart(
            [{"product_id": pid, "quantity": 2}],
            [
                {"product_id": pid, "quantity": 2},
                {"product_id": pid_inactive, "quantity": 1},
            ],
        )

    assert merged == [{"product_id": pid, "quantity": 3}]
    assert len(warnings) == 2


def test_out_of_stock_and_inactive_products_blocked(guest_app):
    client = guest_app.test_client()
    pid_zero = _get_product_id(guest_app, "ITC-GC-02")
    pid_inactive = _get_product_id(guest_app, "ITC-GC-03")

    res_zero = client.post(
        "/add-to-cart",
        data={"product_id": pid_zero, "quantity": 1},
    )
    assert res_zero.status_code == 400
    assert "habis" in res_zero.get_json()["error"].lower()

    res_inactive = client.post(
        "/add-to-cart",
        data={"product_id": pid_inactive, "quantity": 1},
    )
    assert res_inactive.status_code == 400
    assert "tidak tersedia" in res_inactive.get_json()["error"].lower()


def test_manipulated_price_and_quantity_rejected_or_ignored(guest_app):
    client = guest_app.test_client()
    pid = _get_product_id(guest_app, "ITC-GC-01")

    res_neg = client.post(
        "/add-to-cart",
        data={"product_id": pid, "quantity": -5},
    )
    assert res_neg.status_code == 400

    res_over = client.post(
        "/add-to-cart",
        data={"product_id": pid, "quantity": 99},
    )
    assert res_over.status_code == 400

    with client.session_transaction() as sess:
        sess["cart"] = [
            {"product_id": pid, "quantity": 1, "price_num": 1, "price": "Rp 1"}
        ]

    res_cart = client.get("/cart")
    assert res_cart.status_code == 200
    assert b"250.000" in res_cart.data
    assert b"Rp 1<" not in res_cart.data


def test_csrf_required_for_guest_cart_mutations(csrf_app):
    client = csrf_app.test_client()
    pid = _get_product_id(csrf_app, "ITC-GC-01")

    res_no_csrf = client.post(
        "/add-to-cart",
        data={"product_id": pid, "quantity": 1},
    )
    assert res_no_csrf.status_code == 400

    home_html = client.get("/").data.decode("utf-8")
    match = re.search(r'<meta name="csrf-token" content="([^"]+)"', home_html)
    assert match is not None
    token = match.group(1)

    res_with_csrf = client.post(
        "/add-to-cart",
        data={"product_id": pid, "quantity": 1},
        headers={"X-CSRFToken": token},
    )
    assert res_with_csrf.status_code == 200
    assert res_with_csrf.get_json()["cart_count"] == 1


def test_logged_in_user_cart_still_works(guest_app):
    client = guest_app.test_client()
    pid = _get_product_id(guest_app, "ITC-GC-01")

    client.post(
        "/login",
        data={"email": "customer@example.com", "password": "CustPass123!"},
    )
    res_add = client.post(
        "/add-to-cart",
        data={"product_id": pid, "quantity": 2},
    )
    assert res_add.status_code == 200
    assert res_add.get_json()["cart_count"] == 2

    res_cart = client.get("/cart")
    assert res_cart.status_code == 200
    assert b"Mouse Logitech Uji" in res_cart.data

    res_rem = client.post("/remove-from-cart", data={"product_id": pid})
    assert res_rem.status_code == 200
    assert res_rem.get_json()["cart_count"] == 0


def test_logged_in_buy_now_to_checkout_works(guest_app):
    client = guest_app.test_client()
    pid = _get_product_id(guest_app, "ITC-GC-01")

    client.post(
        "/login",
        data={"email": "customer@example.com", "password": "CustPass123!"},
    )
    res_buy = client.post(
        "/buy-now",
        data={"product_id": pid, "quantity": 1},
        follow_redirects=False,
    )
    assert res_buy.status_code == 302
    assert "/checkout" in res_buy.headers["Location"]

    res_checkout = client.get("/checkout")
    assert res_checkout.status_code == 200
    assert b"Mouse Logitech Uji" in res_checkout.data
