import os
import re
import sys
import zlib
from decimal import Decimal

sys.path.insert(
    0,
    os.path.abspath(os.path.join(os.path.dirname(__file__), "../..")),
)

import pytest
from flask import Flask
from flask_wtf.csrf import CSRFProtect
from werkzeug.security import generate_password_hash

os.environ.setdefault("FLASK_SECRET_KEY", "unit-test-secret-key-not-for-prod")
os.environ.setdefault("DB_PASSWORD", "unit-test-db-pass")
os.environ.setdefault("REDIS_PASSWORD", "unit-test-redis-pass")

from app.extensions import db, mail, limiter
from app.models import Order, OrderItem, Payment, Product, User
from app.routes import register_blueprints


def _extract_pdf_text(pdf_bytes: bytes) -> str:
    """Ekstrak string literal PDF (dari stream terkompresi maupun tidak terkompresi)."""
    streams = [pdf_bytes]
    for match in re.finditer(rb"stream\r?\n(.*?)\r?\nendstream", pdf_bytes, re.S):
        raw = match.group(1)
        try:
            streams.append(zlib.decompress(raw))
        except zlib.error:
            streams.append(raw)

    joined = b"\n".join(streams).decode("latin1", errors="ignore")
    # Gabungkan literal string PDF (...) dan hapus pemisah spasi antar fragmen Tj
    literals = re.findall(r"\(([^()]*)\)", joined)
    return " ".join(literals) + "\n" + joined


@pytest.fixture
def invoice_app():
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
    mail.init_app(test_app)

    prev_enabled = limiter.enabled
    limiter.enabled = False
    register_blueprints(test_app)

    with test_app.app_context():
        db.create_all()
        cust_a = User(
            name="Laila Rezky",
            email="laila@example.com",
            phone="081234567890",
            password_hash=generate_password_hash("Password123!"),
            role="Pelanggan",
            status="Aktif",
        )
        cust_b = User(
            name="Pelanggan Lain",
            email="other@example.com",
            phone="081234567891",
            password_hash=generate_password_hash("Password123!"),
            role="Pelanggan",
            status="Aktif",
        )
        product = Product(
            sku="ITC-0001",
            name="MikroTik RB4011iGS+RM",
            category="Aksesori",
            price_num=Decimal("3450000.00"),
            stock=15,
            specs="10-Port Gigabit Router",
            image="uploads/products/test.jpg",
            is_active=True,
        )
        db.session.add_all([cust_a, cust_b, product])
        db.session.flush()

        order_a = Order(
            id="ORD-INV-1001",
            user_id=cust_a.id,
            total_amount=Decimal("6935000.00"),
            shipping_fee=Decimal("35000.00"),
            status="Diproses",
            recipient_name="Laila Rezky",
            recipient_phone="081234567890",
            shipping_address="Jl. Ahmad Yani No. 10",
            province="Kepulauan Riau",
            city="Batam",
            district="Batam Kota",
            postal_code="29444",
        )
        order_b = Order(
            id="ORD-INV-2002",
            user_id=cust_b.id,
            total_amount=Decimal("3485000.00"),
            shipping_fee=Decimal("35000.00"),
            status="Menunggu Pembayaran",
            recipient_name="Pelanggan Lain",
            recipient_phone="081234567891",
            shipping_address="Jl. Sudirman No. 20",
            province="Kepulauan Riau",
            city="Batam",
            district="Sekupang",
            postal_code="29422",
        )
        db.session.add_all([order_a, order_b])
        db.session.flush()

        db.session.add_all([
            OrderItem(
                order_id=order_a.id,
                product_id=product.id,
                quantity=2,
                price_at_purchase=Decimal("3450000.00"),
            ),
            OrderItem(
                order_id=order_b.id,
                product_id=product.id,
                quantity=1,
                price_at_purchase=Decimal("3450000.00"),
            ),
            Payment(
                id="PAY-INV-1001",
                user_id=cust_a.id,
                order_id=order_a.id,
                amount_num=Decimal("6935000.00"),
                method="Transfer BCA",
                status="Disetujui",
            ),
            Payment(
                id="PAY-INV-2002",
                user_id=cust_b.id,
                order_id=order_b.id,
                amount_num=Decimal("3485000.00"),
                method="Transfer Mandiri",
                status="Menunggu Pembayaran",
            ),
        ])
        db.session.commit()

    yield test_app

    with test_app.app_context():
        db.session.remove()
        db.drop_all()
    limiter.enabled = prev_enabled


def test_order_detail_shows_download_invoice_button(invoice_app):
    client = invoice_app.test_client()
    with invoice_app.app_context():
        user = User.query.filter_by(email="laila@example.com").first()
        user_id = user.id

    with client.session_transaction() as sess:
        sess["user_id"] = user_id
        sess["role"] = "Pelanggan"

    resp = client.get("/orders/ORD-INV-1001")
    assert resp.status_code == 200
    body = resp.get_data(as_text=True)
    assert "Unduh Nota PDF" in body
    assert "/orders/ORD-INV-1001/invoice" in body


def test_download_invoice_pdf_valid_header_and_contents(invoice_app, monkeypatch):
    from reportlab import rl_config
    monkeypatch.setattr(rl_config, "pageCompression", 0)

    client = invoice_app.test_client()
    with invoice_app.app_context():
        user = User.query.filter_by(email="laila@example.com").first()
        user_id = user.id

    with client.session_transaction() as sess:
        sess["user_id"] = user_id
        sess["role"] = "Pelanggan"

    resp = client.get("/orders/ORD-INV-1001/invoice")
    assert resp.status_code == 200
    assert resp.mimetype == "application/pdf"
    assert "nota-ORD-INV-1001.pdf" in resp.headers.get("Content-Disposition", "")

    pdf_bytes = resp.data
    assert pdf_bytes.startswith(b"%PDF")

    extracted = _extract_pdf_text(pdf_bytes)
    for expected in (
        "ITCorner.id",
        "NOTA PEMBELIAN",
        "ORD-INV-1001",
        "Laila Rezky",
        "MikroTik RB4011iGS+RM",
        "Rp3.450.000",
        "Rp6.900.000",
        "Rp35.000",
        "Rp6.935.000",
        "Transfer BCA",
        "Disetujui",
        "Terima kasih telah berbelanja di ITCorner.id!",
    ):
        assert expected in extracted


def test_download_invoice_rejects_other_customer_with_404(invoice_app):
    client = invoice_app.test_client()
    with invoice_app.app_context():
        user = User.query.filter_by(email="laila@example.com").first()
        user_id = user.id

    with client.session_transaction() as sess:
        sess["user_id"] = user_id
        sess["role"] = "Pelanggan"

    resp = client.get("/orders/ORD-INV-2002/invoice")
    assert resp.status_code == 404


def test_download_invoice_requires_login(invoice_app):
    client = invoice_app.test_client()
    resp = client.get("/orders/ORD-INV-1001/invoice", follow_redirects=False)
    assert resp.status_code == 302
    assert resp.headers["Location"].endswith("/login")


def test_download_invoice_nonexistent_order_returns_404(invoice_app):
    client = invoice_app.test_client()
    with invoice_app.app_context():
        user = User.query.filter_by(email="laila@example.com").first()
        user_id = user.id

    with client.session_transaction() as sess:
        sess["user_id"] = user_id
        sess["role"] = "Pelanggan"

    resp = client.get("/orders/ORD-DOES-NOT-EXIST/invoice")
    assert resp.status_code == 404


def test_download_invoice_escapes_xml_chars_in_recipient_and_address(invoice_app):
    client = invoice_app.test_client()
    with invoice_app.app_context():
        user = User.query.filter_by(email="laila@example.com").first()
        user_id = user.id
        order = db.session.get(Order, "ORD-INV-1001")
        order.recipient_name = "PT. Maju & Jaya <Admin>"
        order.recipient_phone = "0812<34>&56"
        order.shipping_address = "Jl. Test & Co <Lt. 2>"
        order.district = "Batam & Kota"
        order.city = "Kota <Batam>"
        order.province = "Kepri & Sekitar"
        order.postal_code = "294<1>"
        db.session.commit()

    with client.session_transaction() as sess:
        sess["user_id"] = user_id
        sess["role"] = "Pelanggan"

    resp = client.get("/orders/ORD-INV-1001/invoice")
    assert resp.status_code == 200
    assert resp.data.startswith(b"%PDF")

    import base64

    decompressed_chunks = [_extract_pdf_text(resp.data)]
    for match in re.finditer(rb"stream\r?\n(.*?)endstream", resp.data, re.S):
        raw = match.group(1).strip()
        if raw.endswith(b"~>"):
            try:
                decoded = zlib.decompress(base64.a85decode(raw[:-2], adobe=False))
                decoded_str = decoded.decode("latin1", errors="ignore")
                literals = re.findall(r"\(((?:\\.|[^()\\])*)\)", decoded_str)
                joined_literals = "".join(literals).replace("\\(", "(").replace("\\)", ")").replace("\\\\", "\\")
                decompressed_chunks.append(joined_literals)
                decompressed_chunks.append(decoded_str)
            except Exception:
                pass
    joined_text = "\n".join(decompressed_chunks)
    assert "PT. Maju & Jaya <Admin>" in joined_text
    assert "0812<34>&56" in joined_text
    assert "Jl. Test & Co <Lt. 2>" in joined_text
