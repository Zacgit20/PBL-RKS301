import os
import re
import sys

import pytest
from flask import Flask

sys.path.insert(
    0,
    os.path.abspath(os.path.join(os.path.dirname(__file__), "../..")),
)

os.environ.setdefault("FLASK_SECRET_KEY", "unit-test-secret-key-not-for-prod")
os.environ.setdefault("DB_PASSWORD", "unit-test-db-pass")
os.environ.setdefault("REDIS_PASSWORD", "unit-test-redis-pass")

from app.extensions import csrf, db, limiter, mail
from app.routes import register_blueprints


ROOT_DIR = os.path.abspath(os.path.join(os.path.dirname(__file__), "../.."))
INDEX_TEMPLATE_PATH = os.path.join(ROOT_DIR, "app", "templates", "index.html")
HERO_BANNER_PATH = os.path.join(ROOT_DIR, "app", "static", "images", "hero-laptop.jpg")
FRAMEWORK_IMAGE_PATH = os.path.join(ROOT_DIR, "app", "static", "images", "framework.jpg")


@pytest.fixture
def banner_app():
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
        MIDTRANS_ENABLED=False,
        MIDTRANS_IS_PRODUCTION=False,
    )

    db.init_app(test_app)
    csrf.init_app(test_app)
    mail.init_app(test_app)
    prev_enabled = limiter.enabled
    limiter.enabled = False
    register_blueprints(test_app)

    with test_app.app_context():
        db.create_all()
        yield test_app
        db.session.remove()
        db.drop_all()

    limiter.enabled = prev_enabled


def test_index_template_uses_static_url_for_without_unsplash():
    """Template index.html wajib memakai aset lokal dan bebas URL images.unsplash.com."""
    with open(INDEX_TEMPLATE_PATH, "r", encoding="utf-8") as fh:
        content = fh.read()

    assert "images.unsplash.com" not in content
    assert "unsplash.com" not in content
    assert "url_for('static', filename='images/hero-laptop.jpg')" in content
    assert not re.search(r"<img[^>]+src=['\"]https?://", content, re.IGNORECASE)


def test_homepage_renders_local_banner_image(banner_app):
    """Halaman utama merender path static lokal banner tanpa dependensi eksternal."""
    client = banner_app.test_client()
    res = client.get("/")
    assert res.status_code == 200

    html = res.get_data(as_text=True)
    assert "images.unsplash.com" not in html
    assert "/static/images/hero-laptop.jpg" in html
    assert 'alt="Modern Laptop Workspace"' in html
    assert "object-cover" in html


def test_local_banner_static_endpoint_returns_http_200(banner_app):
    """Endpoint static mengembalikan gambar JPEG banner lokal dengan HTTP 200."""
    assert os.path.isfile(HERO_BANNER_PATH)
    assert os.path.isfile(FRAMEWORK_IMAGE_PATH)

    client = banner_app.test_client()
    res = client.get("/static/images/hero-laptop.jpg")
    assert res.status_code == 200
    assert res.content_type.startswith("image/jpeg")
    assert res.data.startswith(b"\xff\xd8\xff")
    assert len(res.data) == os.path.getsize(HERO_BANNER_PATH)
