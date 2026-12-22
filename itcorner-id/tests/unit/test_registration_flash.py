import os
import sys

sys.path.insert(
    0,
    os.path.abspath(os.path.join(os.path.dirname(__file__), "../..")),
)

import pytest
from flask import Flask, flash
from flask_wtf.csrf import CSRFProtect
from werkzeug.security import generate_password_hash

os.environ.setdefault("FLASK_SECRET_KEY", "unit-test-secret-key-not-for-prod")
os.environ.setdefault("DB_PASSWORD", "unit-test-db-pass")
os.environ.setdefault("REDIS_PASSWORD", "unit-test-redis-pass")

from app.extensions import db, mail, limiter
from app.models import User
from app.routes import register_blueprints


@pytest.fixture
def flash_app():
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

    @test_app.route("/_test_flash/<category>")
    def _test_flash(category):
        flash(f"Pesan uji {category}", category)
        return ("", 204)

    with test_app.app_context():
        db.create_all()
        user = User(
            name="Flash Tester",
            email="flashtester@example.com",
            phone="081234567890",
            password_hash=generate_password_hash("Password123"),
            role="Pelanggan",
            status="Aktif",
        )
        db.session.add(user)
        db.session.commit()

    yield test_app

    with test_app.app_context():
        db.session.remove()
        db.drop_all()
    limiter.enabled = prev_enabled


def test_register_success_flashes_and_redirects_to_login(flash_app):
    client = flash_app.test_client()
    payload = {
        "fullname": "Budi Santoso",
        "email": "budi.santoso@example.com",
        "phone": "081234567899",
        "password": "Password123!",
        "confirm_password": "Password123!",
        "terms": "y",
    }

    resp = client.post("/register", data=payload, follow_redirects=False)
    assert resp.status_code == 302
    assert resp.headers["Location"].endswith("/login")

    login_resp = client.get("/login")
    assert login_resp.status_code == 200
    body = login_resp.get_data(as_text=True)
    expected_msg = "Registrasi berhasil. Silakan masuk menggunakan akun Anda."
    assert body.count(expected_msg) == 1
    assert 'data-flash-container="true"' in body


def test_login_renders_flash_categories(flash_app):
    client = flash_app.test_client()
    for category in ("success", "warning", "danger", "error", "info"):
        client.get(f"/_test_flash/{category}")
        resp = client.get("/login")
        assert resp.status_code == 200
        body = resp.get_data(as_text=True)
        assert body.count(f"Pesan uji {category}") == 1
        assert 'role="alert"' in body


@pytest.mark.parametrize("path", ["/profile", "/addresses", "/orders"])
def test_base_templates_render_flash_once_without_duplication(flash_app, path):
    client = flash_app.test_client()
    with flash_app.app_context():
        user = User.query.filter_by(email="flashtester@example.com").first()
        user_id = user.id

    with client.session_transaction() as sess:
        sess["user_id"] = user_id
        sess["role"] = "Pelanggan"

    client.get("/_test_flash/success")
    resp = client.get(path)
    assert resp.status_code == 200
    body = resp.get_data(as_text=True)
    assert body.count("Pesan uji success") == 1
