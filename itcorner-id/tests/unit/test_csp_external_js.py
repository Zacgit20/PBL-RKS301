import os
import re
import sys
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


INLINE_SCRIPT_RE = re.compile(r"<script(?![^>]*\bsrc=)[^>]*>", re.IGNORECASE)
INLINE_HANDLER_RE = re.compile(r"\bon[a-z]+\s*=", re.IGNORECASE)


@pytest.fixture
def csp_app():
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
            name="Customer CSP",
            email="cust.csp@example.com",
            phone="081234567890",
            password_hash=generate_password_hash("Password123!"),
            role="Pelanggan",
            status="Aktif",
        )
        admin = User(
            name="Admin CSP",
            email="admin.csp@example.com",
            phone="081234567899",
            password_hash=generate_password_hash("AdminPass123!"),
            role="Admin",
            status="Aktif",
        )
        product = Product(
            sku="CSP-PROD-01",
            name="Laptop Uji CSP",
            category="Laptop",
            brand="ThinkPad",
            price_num=Decimal("3000000.00"),
            stock=5,
            is_active=True,
        )
        db.session.add_all([cust, admin, product])
        db.session.flush()

        address = UserAddress(
            user_id=cust.id,
            label="Rumah",
            recipient_name=cust.name,
            recipient_phone=cust.phone,
            address="Jl. CSP No. 1",
            province="Kepulauan Riau",
            city="Batam",
            district="Batam Kota",
            postal_code="29461",
            is_default=True,
        )
        order = Order(
            id="ORD-CSP-001",
            user_id=cust.id,
            total_amount=Decimal("3035000.00"),
            shipping_fee=Decimal("35000.00"),
            status="Menunggu Pembayaran",
            recipient_name=cust.name,
            recipient_phone=cust.phone,
            shipping_address="Jl. CSP No. 1",
            province="Kepulauan Riau",
            city="Batam",
            district="Batam Kota",
            postal_code="29461",
        )
        db.session.add_all([address, order])
        db.session.flush()

        db.session.add(
            OrderItem(
                order_id=order.id,
                product_id=product.id,
                quantity=1,
                price_at_purchase=product.price_num,
            )
        )
        db.session.add(
            Payment(
                id="PAY-CSP-001",
                user_id=cust.id,
                order_id=order.id,
                amount_num=Decimal("3035000.00"),
                method="Midtrans Snap",
                status="Menunggu Pembayaran",
                snap_token="snap-csp-token",
            )
        )
        db.session.commit()

    yield test_app

    with test_app.app_context():
        db.session.remove()
        db.drop_all()
    limiter.enabled = prev_enabled


def _login_user(client, email):
    with client.application.app_context():
        user = User.query.filter_by(email=email).first()
        uid, name, role = user.id, user.name, user.role
    with client.session_transaction() as sess:
        sess["user_id"] = uid
        sess["user_name"] = name
        sess["role"] = role


def _assert_no_inline_js(html):
    assert not INLINE_SCRIPT_RE.search(html), "Masih ditemukan tag <script> inline tanpa src"
    assert not INLINE_HANDLER_RE.search(html), "Masih ditemukan atribut inline event handler"
    assert "/static/script.js" in html


def test_five_externalized_pages_have_no_inline_scripts_or_handlers(csp_app):
    """Kelima halaman tidak memiliki inline <script> maupun inline on* handler dan tetap memakai script.js."""
    client = csp_app.test_client()
    _login_user(client, "cust.csp@example.com")

    with csp_app.app_context():
        prod = Product.query.first()
        prod_id = prod.id
    with client.session_transaction() as sess:
        sess["cart"] = [{"product_id": prod_id, "quantity": 1}]

    checkout_res = client.get("/checkout")
    assert checkout_res.status_code == 200
    checkout_html = checkout_res.get_data(as_text=True)
    _assert_no_inline_js(checkout_html)
    assert 'id="address_id"' in checkout_html
    assert 'id="new-address-fields"' in checkout_html

    orders_res = client.get("/orders")
    assert orders_res.status_code == 200
    orders_html = orders_res.get_data(as_text=True)
    _assert_no_inline_js(orders_html)
    assert 'data-order-notifications="true"' in orders_html
    assert 'data-dismiss-order-notif="true"' in orders_html

    detail_res = client.get("/orders/ORD-CSP-001?pay=1")
    assert detail_res.status_code == 200
    detail_html = detail_res.get_data(as_text=True)
    _assert_no_inline_js(detail_html)
    assert 'id="midtrans-snap-script"' in detail_html
    assert 'data-snap-token="snap-csp-token"' in detail_html
    assert 'data-auto-open="true"' in detail_html

    _login_user(client, "admin.csp@example.com")

    payments_res = client.get("/admin/payments?status=all&inv=PAY-CSP-001")
    assert payments_res.status_code == 200
    payments_html = payments_res.get_data(as_text=True)
    _assert_no_inline_js(payments_html)
    assert 'data-payment-review' in payments_html
    assert 'data-payment-row="PAY-CSP-001"' in payments_html
    assert 'id="payment-detail-panel"' in payments_html

    # AJAX review link fetch (mirip link[data-payment-review]) tetap mengembalikan #payment-detail-panel
    payments_ajax = client.get(
        "/admin/payments?status=all&inv=PAY-CSP-001",
        headers={"X-Requested-With": "XMLHttpRequest"},
    )
    assert payments_ajax.status_code == 200
    assert 'id="payment-detail-panel"' in payments_ajax.get_data(as_text=True)

    products_res = client.get("/admin/products")
    assert products_res.status_code == 200
    products_html = products_res.get_data(as_text=True)
    _assert_no_inline_js(products_html)
    assert 'id="specification-list"' in products_html
    assert 'id="add-specification"' in products_html
    assert 'id="specification-counter"' in products_html
    assert 'class="remove-specification' in products_html


def test_external_script_js_contains_idempotent_guards_and_no_eval(csp_app):
    """script.js eksternal bersifat idempoten, bebas eval/Function, dan memuat 5 handler."""
    client = csp_app.test_client()
    js_res = client.get("/static/script.js")
    assert js_res.status_code == 200
    js = js_res.get_data(as_text=True)

    assert "window.__itcornerScriptInitialized" in js
    assert "eval(" not in js
    assert "new Function" not in js

    for marker in (
        "initCheckoutAddressToggle",
        "initOrderNotifications",
        "initMidtransSnap",
        "initProductSpecificationForm",
        "a[data-payment-review]",
        "panel.replaceChildren.apply",
        "window.snap === 'undefined'",
    ):
        assert marker in js
