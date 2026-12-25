import io
import os
import sys
import tempfile

sys.path.insert(
    0,
    os.path.abspath(os.path.join(os.path.dirname(__file__), "../..")),
)

import pytest
from flask import Flask
from PIL import Image
from werkzeug.security import generate_password_hash

os.environ.setdefault("FLASK_SECRET_KEY", "unit-test-secret-key-not-for-prod")
os.environ.setdefault("DB_PASSWORD", "unit-test-db-pass")
os.environ.setdefault("REDIS_PASSWORD", "unit-test-redis-pass")

from app.extensions import csrf, db, limiter, mail
from app.models import User
from app.routes import register_blueprints
from app.utils.profile_photo import delete_profile_image_file, get_user_initials


def _make_image_bytes(fmt="PNG", size=(64, 64), color=(37, 99, 235)):
    buf = io.BytesIO()
    img = Image.new("RGB", size, color=color)
    img.save(buf, format=fmt)
    buf.seek(0)
    return buf


@pytest.fixture
def profile_app():
    with tempfile.TemporaryDirectory() as tmpdir:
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
            PROFILE_UPLOAD_FOLDER=tmpdir,
        )

        db.init_app(test_app)
        csrf.init_app(test_app)
        mail.init_app(test_app)

        prev_enabled = limiter.enabled
        limiter.enabled = False
        register_blueprints(test_app)

        with test_app.app_context():
            db.create_all()
            admin = User(
                name="Laila Rezky",
                email="laila.admin@example.com",
                password_hash=generate_password_hash("AdminPass123!"),
                role="Admin",
                status="Aktif",
            )
            customer = User(
                name="Budi Santoso",
                email="budi.cust@example.com",
                password_hash=generate_password_hash("CustPass123!"),
                role="Pelanggan",
                status="Aktif",
            )
            db.session.add_all([admin, customer])
            db.session.commit()

        yield test_app

        with test_app.app_context():
            db.session.remove()
            db.drop_all()
        limiter.enabled = prev_enabled


def _login_session(client, user):
    with client.session_transaction() as sess:
        sess["user_id"] = user.id
        sess["email"] = user.email
        sess["user_name"] = user.name
        sess["role"] = user.role


def test_initials_generation():
    assert get_user_initials("Laila Rezky") == "LR"
    assert get_user_initials("Admin Testing F01") == "AF"
    assert get_user_initials("Admin") == "A"
    assert get_user_initials("   ") == "U"


def test_legacy_user_without_photo_shows_initials_and_upload_replace_delete(profile_app):
    client = profile_app.test_client()
    with profile_app.app_context():
        customer = User.query.filter_by(email="budi.cust@example.com").first()
        admin = User.query.filter_by(email="laila.admin@example.com").first()

    # Customer tanpa foto menampilkan inisial BS
    _login_session(client, customer)
    res = client.get("/profile")
    assert res.status_code == 200
    assert b"BS" in res.data
    assert b"Unggah foto baru" in res.data

    # Upload foto valid (PNG -> re-encode JPEG)
    res = client.post(
        "/profile/photo",
        data={"profile_photo": (_make_image_bytes("PNG"), "avatar.png")},
        content_type="multipart/form-data",
        follow_redirects=True,
    )
    assert res.status_code == 200
    assert b"Foto profil berhasil diperbarui." in res.data

    with profile_app.app_context():
        cust_refreshed = db.session.get(User, customer.id)
        first_photo = cust_refreshed.profile_photo
        assert first_photo is not None
        assert first_photo.startswith("uploads/profiles/")
        assert first_photo.endswith(".jpg")
        first_file = os.path.join(
            profile_app.config["PROFILE_UPLOAD_FOLDER"],
            os.path.basename(first_photo),
        )
        assert os.path.isfile(first_file)

    # Ganti foto (WEBP -> JPEG baru, file lama terhapus)
    res = client.post(
        "/profile/photo",
        data={"profile_photo": (_make_image_bytes("WEBP"), "new.webp")},
        content_type="multipart/form-data",
        follow_redirects=True,
    )
    assert res.status_code == 200
    with profile_app.app_context():
        cust_refreshed = db.session.get(User, customer.id)
        second_photo = cust_refreshed.profile_photo
        assert second_photo != first_photo
        assert not os.path.exists(first_file)
        second_file = os.path.join(
            profile_app.config["PROFILE_UPLOAD_FOLDER"],
            os.path.basename(second_photo),
        )
        assert os.path.isfile(second_file)

    # Hapus foto -> kembali ke inisial BS dan file dihapus
    res = client.post("/profile/photo/delete", follow_redirects=True)
    assert res.status_code == 200
    assert b"Foto profil berhasil dihapus." in res.data
    assert b"BS" in res.data
    with profile_app.app_context():
        cust_refreshed = db.session.get(User, customer.id)
        assert cust_refreshed.profile_photo is None
        assert not os.path.exists(second_file)

    # Admin juga bisa upload & tampil inisial LR sebelum upload
    _login_session(client, admin)
    res = client.get("/profile")
    assert res.status_code == 200
    assert b"LR" in res.data


def test_invalid_and_oversized_photo_rejected(profile_app):
    client = profile_app.test_client()
    with profile_app.app_context():
        admin = User.query.filter_by(email="laila.admin@example.com").first()
    _login_session(client, admin)

    # File bukan gambar
    res = client.post(
        "/profile/photo",
        data={"profile_photo": (io.BytesIO(b"not-an-image"), "fake.jpg")},
        content_type="multipart/form-data",
        follow_redirects=True,
    )
    assert res.status_code == 200
    assert b"Gambar tidak valid" in res.data

    # File > 2 MB
    oversized = io.BytesIO(b"0" * (2 * 1024 * 1024 + 10))
    res = client.post(
        "/profile/photo",
        data={"profile_photo": (oversized, "big.jpg")},
        content_type="multipart/form-data",
        follow_redirects=True,
    )
    assert res.status_code == 200
    assert b"Ukuran foto profil maksimal 2 MB." in res.data


def test_delete_profile_image_prevents_path_traversal(profile_app):
    upload_dir = profile_app.config["PROFILE_UPLOAD_FOLDER"]
    outside_file = os.path.join(os.path.dirname(upload_dir), "outside_keep.txt")
    with open(outside_file, "w", encoding="utf-8") as f:
        f.write("keep")
    try:
        assert delete_profile_image_file("uploads/profiles/../../outside_keep.txt", upload_dir) is False
        assert delete_profile_image_file("uploads/products/test.jpg", upload_dir) is False
        assert os.path.exists(outside_file)
    finally:
        if os.path.exists(outside_file):
            os.remove(outside_file)


def test_admin_sidebar_consistent_across_all_pages(profile_app):
    client = profile_app.test_client()
    with profile_app.app_context():
        admin = User.query.filter_by(email="laila.admin@example.com").first()
    _login_session(client, admin)

    admin_routes = [
        "/admin/dashboard",
        "/admin/products",
        "/admin/users",
        "/admin/payments",
        "/admin/orders",
        "/admin/cancellations",
        "/admin/reports",
        "/admin/activation-requests",
    ]
    for route in admin_routes:
        res = client.get(route)
        assert res.status_code == 200, route
        assert b"RUANG KERJA TOKO" in res.data, route
        assert b"ITCorner.id \xe2\x80\xa2 Jakarta" in res.data, route
        assert b"Lihat Toko (Pelanggan)" in res.data, route
        assert b"Pesanan" in res.data, route
        assert b"Pembatalan" in res.data, route
        assert b"admin-sidebar-body" in res.data, route
        assert b"LR" in res.data, route
        assert b"Data dashboard dari database" not in res.data, route
        assert b"Data laporan dari database" not in res.data, route
