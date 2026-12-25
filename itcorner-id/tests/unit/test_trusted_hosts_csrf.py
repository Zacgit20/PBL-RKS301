import logging
import os
import sys

import pytest
from flask import Flask
from flask_wtf.csrf import CSRFProtect

sys.path.insert(
    0,
    os.path.abspath(os.path.join(os.path.dirname(__file__), "../..")),
)

os.environ.setdefault("FLASK_SECRET_KEY", "unit-test-secret-key-not-for-prod")
os.environ.setdefault("DB_PASSWORD", "unit-test-db-pass")
os.environ.setdefault("REDIS_PASSWORD", "unit-test-redis-pass")

from app.app import app as prod_app, register_error_handlers


@pytest.fixture
def hardened_app():
    test_app = Flask(__name__)
    test_app.config.update(
        TESTING=True,
        SECRET_KEY="unit-test-secret-key",
        WTF_CSRF_ENABLED=True,
        TRUSTED_HOSTS=list(prod_app.config["TRUSTED_HOSTS"]),
    )
    CSRFProtect(test_app)
    register_error_handlers(test_app)

    @test_app.route("/ping", methods=["GET", "POST"])
    def _ping():
        return "ok", 200

    return test_app


@pytest.mark.parametrize(
    "host",
    ["itcorner.id", "127.0.0.1", "127.0.0.1:5000", "localhost"],
)
def test_trusted_hosts_allows_configured_hosts(hardened_app, host):
    client = hardened_app.test_client()
    res = client.get("/ping", headers={"Host": host})
    assert res.status_code == 200


@pytest.mark.parametrize(
    "host",
    ["10.10.10.2", "evil.example.com", "itcorner.id.", "itcorner.id.:443", "fake.itcorner.id"],
)
def test_trusted_hosts_rejects_untrusted_and_trailing_dot(hardened_app, host):
    client = hardened_app.test_client()
    res = client.get("/ping", headers={"Host": host})
    assert res.status_code == 400


def test_handle_csrf_error_logs_reason_without_secrets(hardened_app, caplog):
    client = hardened_app.test_client()
    with client.session_transaction() as sess:
        sess["user_id"] = 99

    with caplog.at_level(logging.WARNING):
        res = client.post(
            "/ping",
            data={"sample": "value"},
        )

    assert res.status_code == 400
    assert "CSRF token tidak cocok atau kedaluwarsa" in res.get_data(as_text=True)
    assert "CSRF VALIDATION FAILED: path=/ping, user_id=99, IP=127.0.0.1, reason=" in caplog.text
    assert "The CSRF token is missing." in caplog.text
    assert "session=" not in caplog.text.lower()
    assert "csrf_token=" not in caplog.text.lower()


def test_sqlalchemy_engine_applies_pool_pre_ping_and_recycle():
    from app.extensions import db

    assert prod_app.config["SQLALCHEMY_ENGINE_OPTIONS"] == {
        "pool_pre_ping": True,
        "pool_recycle": 300,
    }
    with prod_app.app_context():
        pool = db.engine.pool
        assert pool._pre_ping is True
        assert pool._recycle == 300
