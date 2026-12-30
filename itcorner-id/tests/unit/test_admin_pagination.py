import os
import re
import sys
from datetime import datetime, timedelta, timezone
from decimal import Decimal
from io import BytesIO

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
from app.models import (
    ActivationRequest,
    Order,
    OrderCancellationRequest,
    OrderItem,
    Payment,
    Product,
    User,
)
from app.routes import register_blueprints
from app.utils.pagination import build_page_numbers, paginate_query, parse_page_arg


ROOT_DIR = os.path.abspath(os.path.join(os.path.dirname(__file__), "../.."))


@pytest.fixture
def pagination_app():
    test_app = Flask(
        __name__,
        template_folder=os.path.join(ROOT_DIR, "app", "templates"),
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
    )

    db.init_app(test_app)
    csrf.init_app(test_app)
    mail.init_app(test_app)
    prev_enabled = limiter.enabled
    limiter.enabled = False
    register_blueprints(test_app)

    base_dt = datetime.now(timezone.utc).replace(tzinfo=None, microsecond=0) - timedelta(days=5)

    with test_app.app_context():
        db.create_all()

        admin = User(
            name="Admin Paginasi",
            email="admin.pag@example.com",
            phone="081200000001",
            password_hash=generate_password_hash("AdminPass123!"),
            role="Admin",
            status="Aktif",
        )
        db.session.add(admin)

        customers = []
        # 14 pelanggan + 1 admin = 15 pengguna
        for idx in range(1, 15):
            cust = User(
                name=f"Pelanggan Uji {idx:02d}",
                email=f"cust{idx:02d}.pag@example.com",
                phone=f"08120000{idx:04d}",
                password_hash=generate_password_hash("Password123!"),
                role="Pelanggan",
                status="Nonaktif" if idx <= 12 else "Aktif",
            )
            customers.append(cust)
        db.session.add_all(customers)
        db.session.flush()

        # 12 pengajuan aktivasi menunggu persetujuan
        for idx in range(12):
            db.session.add(
                ActivationRequest(
                    user_id=customers[idx].id,
                    token_hash=f"{idx:064x}",
                    expires_at=datetime.now(timezone.utc) + timedelta(days=1),
                    verified_at=datetime.now(timezone.utc) - timedelta(hours=24 - idx),
                    status="Menunggu Persetujuan",
                )
            )

        # 23 produk (15 Laptop, 8 Monitor)
        products = []
        for idx in range(1, 24):
            cat = "Laptop" if idx <= 15 else "Monitor"
            prod = Product(
                sku=f"PG-SKU-{idx:02d}",
                name=f"Produk Paginasi {idx:02d}",
                category=cat,
                brand="ASUS",
                price_num=Decimal("100000.00") * idx,
                stock=10 if idx % 3 != 0 else 3,
                is_active=True,
                updated_at=base_dt + timedelta(minutes=idx),
            )
            products.append(prod)
        db.session.add_all(products)
        db.session.flush()

        # 15 pesanan + 15 pembayaran Disetujui (tercakup dalam periode laporan 30 hari)
        orders = []
        for idx in range(1, 16):
            oid = f"ORD-PG-{idx:02d}"
            order_status = "Diproses" if idx <= 11 else "Menunggu Pembayaran"
            pay_status = "Disetujui" if idx <= 15 else "Menunggu Approval"
            amount = Decimal("100000.00") * idx
            order = Order(
                id=oid,
                user_id=customers[0].id,
                total_amount=amount,
                shipping_fee=Decimal("0.00"),
                status=order_status,
                recipient_name=f"Penerima {idx:02d}",
                recipient_phone="081234567890",
                shipping_address="Jl. Paginasi No. 1",
                province="Kepulauan Riau",
                city="Batam",
                district="Batam Kota",
                postal_code="29461",
                created_at=base_dt + timedelta(minutes=idx),
            )
            orders.append(order)
            db.session.add(order)
            db.session.flush()
            db.session.add(
                OrderItem(
                    order_id=oid,
                    product_id=products[0].id,
                    quantity=1,
                    price_at_purchase=amount,
                )
            )
            db.session.add(
                Payment(
                    id=f"PAY-PG-{idx:02d}",
                    user_id=customers[0].id,
                    order_id=oid,
                    amount_num=amount,
                    method="Transfer BCA",
                    status=pay_status,
                    payment_date=base_dt + timedelta(minutes=idx),
                )
            )

        # Tambah 3 pembayaran Menunggu Approval (total pembayaran = 18)
        for idx in range(16, 19):
            oid = f"ORD-PG-{idx:02d}"
            amount = Decimal("50000.00")
            order = Order(
                id=oid,
                user_id=customers[1].id,
                total_amount=amount,
                shipping_fee=Decimal("0.00"),
                status="Menunggu Pembayaran",
                recipient_name=f"Penerima {idx:02d}",
                recipient_phone="081234567890",
                shipping_address="Jl. Paginasi No. 2",
                province="Kepulauan Riau",
                city="Batam",
                district="Batam Kota",
                postal_code="29461",
                created_at=base_dt + timedelta(minutes=idx),
            )
            db.session.add(order)
            db.session.flush()
            db.session.add(
                Payment(
                    id=f"PAY-PG-{idx:02d}",
                    user_id=customers[1].id,
                    order_id=oid,
                    amount_num=amount,
                    method="Transfer BCA",
                    status="Menunggu Approval",
                    payment_date=base_dt + timedelta(minutes=idx),
                )
            )

        # 14 permintaan pembatalan (12 Menunggu Persetujuan, 2 Ditolak)
        for idx in range(1, 15):
            db.session.add(
                OrderCancellationRequest(
                    order_id=f"ORD-PG-{idx:02d}",
                    user_id=customers[0].id,
                    reason_category="Berubah pikiran",
                    reason_detail=f"Detail batal {idx:02d}",
                    previous_order_status="Diproses",
                    status="Menunggu Persetujuan" if idx <= 12 else "Ditolak",
                    created_at=base_dt + timedelta(minutes=idx),
                )
            )

        db.session.commit()

    yield test_app

    with test_app.app_context():
        db.session.remove()
        db.drop_all()
    limiter.enabled = prev_enabled


def _login_admin(client):
    with client.application.app_context():
        admin = User.query.filter_by(email="admin.pag@example.com").first()
        uid, name, role = admin.id, admin.name, admin.role
    with client.session_transaction() as sess:
        sess["user_id"] = uid
        sess["user_name"] = name
        sess["role"] = role


def _extract_matches(html, pattern):
    return re.findall(pattern, html)


def test_pagination_helper_edge_cases(pagination_app):
    assert parse_page_arg(None) == 1
    assert parse_page_arg("") == 1
    assert parse_page_arg("abc") == 1
    assert parse_page_arg("0") == 1
    assert parse_page_arg("-3") == 1
    assert parse_page_arg("3") == 3
    assert parse_page_arg(True) == 1

    assert build_page_numbers(1, 1) == [1]
    assert build_page_numbers(3, 5) == [1, 2, 3, 4, 5]
    assert build_page_numbers(1, 10) == [1, 2, 3, None, 10]
    assert build_page_numbers(6, 12) == [1, None, 4, 5, 6, 7, 8, None, 12]
    assert build_page_numbers(12, 12) == [1, None, 10, 11, 12]

    with pagination_app.app_context():
        items_empty, meta_empty = paginate_query(Product.query.filter(Product.id == -1), 5)
        assert items_empty == []
        assert meta_empty["page"] == 1
        assert meta_empty["pages"] == 1
        assert meta_empty["total"] == 0
        assert meta_empty["start_item"] == 0
        assert meta_empty["end_item"] == 0
        assert meta_empty["has_prev"] is False
        assert meta_empty["has_next"] is False

        items_clamped, meta_clamped = paginate_query(Product.query.order_by(Product.id.asc()), 999)
        assert meta_clamped["page"] == 3
        assert meta_clamped["pages"] == 3
        assert len(items_clamped) == 3
        assert meta_clamped["start_item"] == 21
        assert meta_clamped["end_item"] == 23
        assert meta_clamped["has_prev"] is True
        assert meta_clamped["has_next"] is False


def test_admin_products_pagination_filters_and_crud(pagination_app):
    client = pagination_app.test_client()
    _login_admin(client)

    seen = []
    expected_counts = {1: 10, 2: 10, 3: 3}
    for page, count in expected_counts.items():
        res = client.get(f"/admin/products?page={page}")
        assert res.status_code == 200
        html = res.get_data(as_text=True)
        names = _extract_matches(html, r"Produk Paginasi \d{2}")
        # Hapus duplikat dari judul form edit bila ada (tidak ada edit di sini)
        assert len(names) == count, f"page={page}: {names}"
        assert "23 produk terdaftar di katalog" in html
        assert f'aria-current="page"' in html
        assert f"Halaman <span class=\"font-semibold text-slate-700\">{page}</span> dari <span class=\"font-semibold text-slate-700\">3</span>" in html
        seen.extend(names)

    assert len(seen) == 23
    assert len(set(seen)) == 23

    # Filter kategori + pencarian dipertahankan saat berpindah halaman
    f_p1 = client.get("/admin/products?category=Laptop&q=Produk+Paginasi")
    assert f_p1.status_code == 200
    f_html1 = f_p1.get_data(as_text=True)
    assert len(_extract_matches(f_html1, r"Produk Paginasi \d{2}")) == 10
    assert "category=Laptop" in f_html1
    assert "q=Produk" in f_html1
    assert "page=2" in f_html1

    f_p2 = client.get("/admin/products?category=Laptop&q=Produk+Paginasi&page=2")
    assert f_p2.status_code == 200
    f_html2 = f_p2.get_data(as_text=True)
    assert len(_extract_matches(f_html2, r"Produk Paginasi \d{2}")) == 5
    assert "category=Laptop" in f_html2
    assert "page=1" in f_html2

    # Invalid page di-clamp aman
    assert client.get("/admin/products?page=invalid").status_code == 200
    assert "Halaman <span class=\"font-semibold text-slate-700\">1</span>" in client.get("/admin/products?page=0").get_data(as_text=True)
    assert "Halaman <span class=\"font-semibold text-slate-700\">3</span>" in client.get("/admin/products?page=99").get_data(as_text=True)

    # CRUD produk tetap berjalan
    with pagination_app.app_context():
        p_id = Product.query.filter_by(sku="PG-SKU-05").first().id
    edit_res = client.get(f"/admin/products?edit={p_id}&page=2")
    assert edit_res.status_code == 200
    assert "Edit produk" in edit_res.get_data(as_text=True)
    assert "Produk Paginasi 05" in edit_res.get_data(as_text=True)

    save_res = client.post(
        "/admin/product/save",
        data={
            "name": "Produk Baru Paginasi",
            "category": "Audio",
            "brand": "HyperX",
            "price": "250000",
            "stock": "5",
            "description": "Produk uji CRUD",
        },
        follow_redirects=True,
    )
    assert save_res.status_code == 200
    assert "Produk Baru Paginasi" in save_res.get_data(as_text=True)
    assert "24 produk terdaftar di katalog" in save_res.get_data(as_text=True)


def test_admin_users_pagination_and_filters(pagination_app):
    client = pagination_app.test_client()
    _login_admin(client)

    seen_emails = []
    for page, count in ((1, 10), (2, 5)):
        res = client.get(f"/admin/users?page={page}")
        assert res.status_code == 200
        html = res.get_data(as_text=True)
        emails = _extract_matches(html, r"(?:admin|cust\d{2})\.pag@example\.com")
        assert len(emails) == count
        seen_emails.extend(emails)

    assert len(seen_emails) == 15
    assert len(set(seen_emails)) == 15

    # Filter status=Nonaktif (12 user) -> 10 di page 1, 2 di page 2, filter dipertahankan
    p1 = client.get("/admin/users?role=Pelanggan&status=Nonaktif")
    h1 = p1.get_data(as_text=True)
    assert len(_extract_matches(h1, r"cust\d{2}\.pag@example\.com")) == 10
    assert "role=Pelanggan" in h1
    assert "status=Nonaktif" in h1
    assert "page=2" in h1

    p2 = client.get("/admin/users?role=Pelanggan&status=Nonaktif&page=2")
    h2 = p2.get_data(as_text=True)
    assert len(_extract_matches(h2, r"cust\d{2}\.pag@example\.com")) == 2
    assert "role=Pelanggan" in h2
    assert "status=Nonaktif" in h2


def test_admin_orders_pagination_filters_and_cross_page_detail(pagination_app):
    client = pagination_app.test_client()
    _login_admin(client)

    seen_ids = []
    for page, count in ((1, 10), (2, 8)):
        res = client.get(f"/admin/orders?page={page}")
        assert res.status_code == 200
        html = res.get_data(as_text=True)
        # Ambil baris tabel pesanan saja (menghindari duplikasi di panel detail)
        tbody = html.split("<tbody>")[1].split("</tbody>")[0] if "<tbody>" in html else html.split("<tbody")[1].split("</tbody>")[0]
        oids = _extract_matches(tbody, r"order=(ORD-PG-\d{2})")
        assert len(oids) == count
        seen_ids.extend(oids)

    assert len(seen_ids) == 18
    assert len(set(seen_ids)) == 18

    # Filter Diproses (11 order) -> page 1 = 10, page 2 = 1
    p1_html = client.get("/admin/orders?status=Diproses").get_data(as_text=True)
    tbody1 = p1_html.split("<tbody")[1].split("</tbody>")[0]
    assert len(_extract_matches(tbody1, r"order=(ORD-PG-\d{2})")) == 10
    assert "status=Diproses" in p1_html
    assert "page=2" in p1_html

    p2_html = client.get("/admin/orders?status=Diproses&page=2").get_data(as_text=True)
    tbody2 = p2_html.split("<tbody")[1].split("</tbody>")[0]
    assert len(_extract_matches(tbody2, r"order=(ORD-PG-\d{2})")) == 1

    # Detail cross-page tetap bisa dibuka
    cross_html = client.get("/admin/orders?page=1&order=ORD-PG-01").get_data(as_text=True)
    assert "Pesanan #ORD-PG-01" in cross_html


def test_admin_payments_pagination_preserves_status_all(pagination_app):
    client = pagination_app.test_client()
    _login_admin(client)

    seen = []
    for page, count in ((1, 10), (2, 8)):
        res = client.get(f"/admin/payments?status=all&page={page}")
        assert res.status_code == 200
        html = res.get_data(as_text=True)
        rows = _extract_matches(html, r'data-payment-row="(PAY-PG-\d{2})"')
        assert len(rows) == count
        assert "status=all" in html
        seen.extend(rows)

    assert len(seen) == 18
    assert len(set(seen)) == 18

    # Link pagination & review mempertahankan status=all dan page
    p2_html = client.get("/admin/payments?status=all&page=2&inv=PAY-PG-01").get_data(as_text=True)
    assert "ID Pembayaran: PAY-PG-01" in p2_html
    assert "page=1" in p2_html
    assert "status=all" in p2_html
    assert "page=2" in p2_html


def test_admin_cancellations_and_activation_requests_pagination(pagination_app):
    client = pagination_app.test_client()
    _login_admin(client)

    # Pembatalan: total 14 (page 1 = 10, page 2 = 4)
    seen_c = []
    for page, count in ((1, 10), (2, 4)):
        res = client.get(f"/admin/cancellations?page={page}")
        assert res.status_code == 200
        html = res.get_data(as_text=True)
        ids = _extract_matches(html, r"Detail batal \d{2}")
        assert len(ids) == count
        assert "12 menunggu persetujuan" in html
        seen_c.extend(ids)
    assert len(seen_c) == 14
    assert len(set(seen_c)) == 14

    # Filter status=Menunggu Persetujuan (12) -> page 1 = 10, page 2 = 2
    cf2 = client.get("/admin/cancellations?status=Menunggu+Persetujuan&page=2")
    assert len(_extract_matches(cf2.get_data(as_text=True), r"Detail batal \d{2}")) == 2

    # Pengajuan aktivasi: total 12 (page 1 = 10, page 2 = 2)
    seen_a = []
    for page, count in ((1, 10), (2, 2)):
        res = client.get(f"/admin/activation-requests?page={page}")
        assert res.status_code == 200
        html = res.get_data(as_text=True)
        emails = _extract_matches(html, r"cust\d{2}\.pag@example\.com")
        assert len(emails) == count
        seen_a.extend(emails)
    assert len(seen_a) == 12
    assert len(set(seen_a)) == 12


def test_admin_reports_pagination_keeps_full_totals_and_exports(pagination_app):
    client = pagination_app.test_client()
    _login_admin(client)

    start_date = (datetime.now(timezone.utc).date() - timedelta(days=29)).isoformat()
    end_date = datetime.now(timezone.utc).date().isoformat()
    # Total omzet = sum(1..15) * 100.000 = 120 * 100.000 = Rp12.000.000
    seen_p = []
    for page, count in ((1, 10), (2, 5)):
        res = client.get(f"/admin/reports?start_date={start_date}&end_date={end_date}&page={page}")
        assert res.status_code == 200
        html = res.get_data(as_text=True)
        tbody = html.split("<tbody")[1].split("</tbody>")[0]
        pids = _extract_matches(tbody, r"PAY-PG-\d{2}")
        assert len(pids) == count
        assert "<p class=\"text-2xl font-bold text-slate-900\">15</p>" in html
        assert "Rp12.000.000" in html
        assert f"start_date={start_date}" in html
        assert f"end_date={end_date}" in html
        seen_p.extend(pids)

    assert len(seen_p) == 15
    assert len(set(seen_p)) == 15

    # Ekspor Excel harus tetap mencakup seluruh 15 transaksi meski diminta dari halaman 2
    excel_res = client.get(f"/admin/reports/export/excel?start_date={start_date}&end_date={end_date}")
    assert excel_res.status_code == 200
    from openpyxl import load_workbook

    wb = load_workbook(BytesIO(excel_res.data))
    ws = wb.active
    exported_ids = [ws.cell(row=r, column=1).value for r in range(5, 20)]
    assert len([x for x in exported_ids if str(x).startswith("PAY-PG-")]) == 15

    pdf_res = client.get(f"/admin/reports/export/pdf?start_date={start_date}&end_date={end_date}")
    assert pdf_res.status_code == 200
    assert pdf_res.data.startswith(b"%PDF")
