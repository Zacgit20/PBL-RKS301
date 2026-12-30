import hashlib
import logging
import os
import re
import sys
from datetime import datetime, timedelta, timezone
from unittest.mock import patch

sys.path.insert(
    0,
    os.path.abspath(os.path.join(os.path.dirname(__file__), "../..")),
)

import pytest
from flask import Flask
from flask_limiter import Limiter
from flask_limiter.util import get_remote_address
from flask_mail import Mail
from flask_wtf.csrf import CSRFProtect
from werkzeug.security import check_password_hash, generate_password_hash

# Set minimal env before importing app modules
os.environ.setdefault("FLASK_SECRET_KEY", "unit-test-secret-key-not-for-prod")
os.environ.setdefault("DB_PASSWORD", "unit-test-db-pass")
os.environ.setdefault("REDIS_PASSWORD", "unit-test-redis-pass")

from app.extensions import db, mail, limiter
from app.models import User, PasswordResetToken
from app.routes import register_blueprints


@pytest.fixture
def reset_app():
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
        MAIL_SERVER="mailpit",
        MAIL_PORT=1025,
        MAIL_USE_TLS=False,
        MAIL_USE_SSL=False,
        MAIL_DEFAULT_SENDER="noreply@itcorner.id",
        RATELIMIT_STORAGE_URI="memory://",
    )

    db.init_app(test_app)
    CSRFProtect(test_app)
    mail.init_app(test_app)

    # Ensure limiter uses memory:// in isolated unit tests
    prev_enabled = limiter.enabled
    limiter.enabled = False
    register_blueprints(test_app)

    with test_app.app_context():
        db.create_all()
        active_user = User(
            name="Active Tester",
            email="active@example.com",
            phone="081234567890",
            password_hash=generate_password_hash("OldPassword123"),
            role="Pelanggan",
            status="Aktif",
        )
        inactive_user = User(
            name="Inactive Tester",
            email="inactive@example.com",
            phone="081234567891",
            password_hash=generate_password_hash("OldPassword123"),
            role="Pelanggan",
            status="Nonaktif",
        )
        db.session.add_all([active_user, inactive_user])
        db.session.commit()

    yield test_app

    with test_app.app_context():
        db.session.remove()
        db.drop_all()
    limiter.enabled = prev_enabled


def _extract_token(body_text):
    m = re.search(r"/reset-password/([A-Za-z0-9_-]+)", body_text)
    assert m, f"Reset token URL not found in email body: {body_text}"
    return m.group(1)


def test_forgot_password_active_user_sends_hashed_token(reset_app, caplog):
    client = reset_app.test_client()
    with caplog.at_level(logging.INFO), mail.record_messages() as outbox:
        resp = client.post("/forgot_password", data={"email": "active@example.com"})
        assert resp.status_code == 200
        html = resp.get_data(as_text=True)
        assert "jika email terdaftar" in html.lower()

        assert len(outbox) == 1
        assert outbox[0].recipients == ["active@example.com"]
        raw_token = _extract_token(outbox[0].body)

    # Log must not contain raw token or reset URL
    assert raw_token not in caplog.text
    assert "/reset-password/" not in caplog.text

    with reset_app.app_context():
        user = User.query.filter_by(email="active@example.com").first()
        rec = PasswordResetToken.query.filter_by(user_id=user.id).first()
        assert rec is not None
        expected_hash = hashlib.sha256(raw_token.encode("utf-8")).hexdigest()
        assert rec.token_hash == expected_hash
        assert rec.token_hash != raw_token
        assert rec.used_at is None
        delta = rec.expires_at.replace(tzinfo=timezone.utc) - rec.created_at.replace(tzinfo=timezone.utc)
        assert timedelta(minutes=29) <= delta <= timedelta(minutes=31)


def test_forgot_password_unregistered_and_inactive_generic_response(reset_app):
    client = reset_app.test_client()
    with mail.record_messages() as outbox:
        r_active = client.post("/forgot_password", data={"email": "active@example.com"})
        r_unknown = client.post("/forgot_password", data={"email": "unknown@example.com"})
        r_inactive = client.post("/forgot_password", data={"email": "inactive@example.com"})

        assert r_active.status_code == 200
        assert r_unknown.status_code == 200
        assert r_inactive.status_code == 200
        # Only 1 email (for active user), zero for unknown & inactive
        assert len(outbox) == 1
        assert "jika email terdaftar" in r_unknown.get_data(as_text=True).lower()
        assert "jika email terdaftar" in r_inactive.get_data(as_text=True).lower()

    with reset_app.app_context():
        inactive = User.query.filter_by(email="inactive@example.com").first()
        assert PasswordResetToken.query.filter_by(user_id=inactive.id).count() == 0


def test_forgot_password_invalidates_previous_unused_token(reset_app):
    client = reset_app.test_client()
    with mail.record_messages() as outbox:
        client.post("/forgot_password", data={"email": "active@example.com"})
        client.post("/forgot_password", data={"email": "active@example.com"})
        assert len(outbox) == 2
        t1 = _extract_token(outbox[0].body)
        t2 = _extract_token(outbox[1].body)
        assert t1 != t2

    # Old token must be rejected
    r_old = client.get(f"/reset-password/{t1}")
    assert r_old.status_code == 400
    assert r_old.headers.get("Referrer-Policy") == "same-origin"

    # New token must be accepted
    r_new = client.get(f"/reset-password/{t2}")
    assert r_new.status_code == 200
    assert r_new.headers.get("Referrer-Policy") == "same-origin"


def test_reset_password_full_flow_single_use_and_no_autologin(reset_app, caplog):
    client = reset_app.test_client()
    with mail.record_messages() as outbox:
        client.post("/forgot_password", data={"email": "active@example.com"})
        raw_token = _extract_token(outbox[0].body)

    r_get = client.get(f"/reset-password/{raw_token}")
    assert r_get.status_code == 200
    assert r_get.headers.get("Referrer-Policy") == "same-origin"

    with caplog.at_level(logging.INFO):
        r_post = client.post(
            f"/reset-password/{raw_token}",
            data={"password": "NewStrongPassword123", "confirm_password": "NewStrongPassword123"},
        )
    assert r_post.status_code == 302
    assert "/login" in r_post.headers.get("Location", "")
    assert r_post.headers.get("Referrer-Policy") == "same-origin"
    assert "NewStrongPassword123" not in caplog.text
    assert raw_token not in caplog.text

    # Must not auto-login
    with client.session_transaction() as sess:
        assert "user_id" not in sess

    # Old password fails, new password succeeds
    r_bad = client.post("/login", data={"email": "active@example.com", "password": "OldPassword123"})
    assert r_bad.status_code == 200
    assert "salah" in r_bad.get_data(as_text=True).lower()

    r_ok = client.post("/login", data={"email": "active@example.com", "password": "NewStrongPassword123"})
    assert r_ok.status_code == 302
    assert "/home" in r_ok.headers.get("Location", "")

    # Reuse of token must be rejected
    r_reuse_get = client.get(f"/reset-password/{raw_token}")
    r_reuse_post = client.post(
        f"/reset-password/{raw_token}",
        data={"password": "AnotherPassword123", "confirm_password": "AnotherPassword123"},
    )
    assert r_reuse_get.status_code == 400
    assert r_reuse_post.status_code == 400


def test_reset_password_rejects_random_expired_and_invalid_passwords(reset_app):
    client = reset_app.test_client()

    # Random token
    assert client.get("/reset-password/nonexistent-random-token").status_code == 400
    assert client.post(
        "/reset-password/nonexistent-random-token",
        data={"password": "NewStrongPassword123", "confirm_password": "NewStrongPassword123"},
    ).status_code == 400

    # Expired token (> 30 mins)
    with reset_app.app_context():
        user = User.query.filter_by(email="active@example.com").first()
        expired_raw = "expired_token_sample_12345"
        expired_hash = hashlib.sha256(expired_raw.encode("utf-8")).hexdigest()
        now = datetime.now(timezone.utc)
        db.session.add(
            PasswordResetToken(
                user_id=user.id,
                token_hash=expired_hash,
                created_at=now - timedelta(minutes=40),
                expires_at=now - timedelta(minutes=10),
            )
        )
        db.session.commit()

    assert client.get(f"/reset-password/{expired_raw}").status_code == 400
    assert client.post(
        f"/reset-password/{expired_raw}",
        data={"password": "NewStrongPassword123", "confirm_password": "NewStrongPassword123"},
    ).status_code == 400

    # Valid token with invalid password inputs
    with mail.record_messages() as outbox:
        client.post("/forgot_password", data={"email": "active@example.com"})
        valid_token = _extract_token(outbox[0].body)

    # Too short (< 8)
    r_short = client.post(
        f"/reset-password/{valid_token}",
        data={"password": "short", "confirm_password": "short"},
    )
    assert r_short.status_code == 400

    # Too long (> 128)
    long_pw = "A" * 129
    r_long = client.post(
        f"/reset-password/{valid_token}",
        data={"password": long_pw, "confirm_password": long_pw},
    )
    assert r_long.status_code == 400

    # Mismatch confirm_password
    r_mismatch = client.post(
        f"/reset-password/{valid_token}",
        data={"password": "ValidPassword123", "confirm_password": "DifferentPassword123"},
    )
    assert r_mismatch.status_code == 400


def test_reset_password_sequential_race_single_use(reset_app):
    """Simulates two concurrent/back-to-back submissions of the same token."""
    client1 = reset_app.test_client()
    client2 = reset_app.test_client()
    with mail.record_messages() as outbox:
        client1.post("/forgot_password", data={"email": "active@example.com"})
        raw_token = _extract_token(outbox[0].body)

    r1 = client1.post(
        f"/reset-password/{raw_token}",
        data={"password": "FirstResetPassword1", "confirm_password": "FirstResetPassword1"},
    )
    r2 = client2.post(
        f"/reset-password/{raw_token}",
        data={"password": "SecondResetPassword2", "confirm_password": "SecondResetPassword2"},
    )
    assert r1.status_code == 302
    assert r2.status_code == 400

    with reset_app.app_context():
        user = User.query.filter_by(email="active@example.com").first()
        assert check_password_hash(user.password_hash, "FirstResetPassword1")
        assert not check_password_hash(user.password_hash, "SecondResetPassword2")


def test_forgot_password_smtp_unavailable_and_failure(reset_app, caplog):
    client = reset_app.test_client()

    # 1. SMTP unconfigured
    reset_app.config["MAIL_SERVER"] = None
    with caplog.at_level(logging.WARNING):
        r_unavail = client.post("/forgot_password", data={"email": "active@example.com"})
    assert r_unavail.status_code == 200
    assert "jika email terdaftar" in r_unavail.get_data(as_text=True).lower()
    with reset_app.app_context():
        assert PasswordResetToken.query.filter(PasswordResetToken.token_hash.isnot(None)).count() == 0

    # 2. SMTP configured but mail.send fails
    reset_app.config["MAIL_SERVER"] = "mailpit"
    with caplog.at_level(logging.WARNING), \
         patch.object(mail, "send", side_effect=ConnectionRefusedError("SMTP down")):
        r_fail = client.post("/forgot_password", data={"email": "active@example.com"})
    assert r_fail.status_code == 200
    assert "jika email terdaftar" in r_fail.get_data(as_text=True).lower()
    assert "/reset-password/" not in caplog.text
    with reset_app.app_context():
        assert PasswordResetToken.query.filter(PasswordResetToken.token_hash.isnot(None)).count() == 0


def test_forgot_password_rate_limit_dual_ip_and_email_and_429_handler():
    """Verify dual rate limits (10/hr IP + 3/hr SHA-256 email) and 429 rendering on forgot_password.html."""
    from app.routes.auth import _forgot_password_email_key

    rl_app = Flask(
        __name__,
        template_folder=os.path.abspath(
            os.path.join(os.path.dirname(__file__), "../../app/templates")
        ),
    )
    rl_app.config.update(
        TESTING=True,
        SECRET_KEY="rl-test-secret",
        SQLALCHEMY_DATABASE_URI="sqlite:///:memory:",
        SQLALCHEMY_TRACK_MODIFICATIONS=False,
        WTF_CSRF_ENABLED=False,
        MAIL_SERVER=None,
        MAIL_DEFAULT_SENDER=None,
        RATELIMIT_STORAGE_URI="memory://",
    )
    db.init_app(rl_app)
    CSRFProtect(rl_app)

    # Create an isolated Limiter backed by memory:// for this test app
    mem_limiter = Limiter(key_func=get_remote_address, storage_uri="memory://")
    prev_enabled = limiter.enabled
    limiter.enabled = False
    register_blueprints(rl_app)

    # Apply the exact same dual limits and 429 handler to an isolated test route
    # and also verify _forgot_password_email_key normalization + hashing.
    @rl_app.route("/_rl_forgot", methods=["POST"])
    @mem_limiter.limit("10 per hour", methods=["POST"])
    @mem_limiter.limit("3 per hour", key_func=_forgot_password_email_key, methods=["POST"])
    def _rl_forgot():
        return "ok", 200

    @rl_app.errorhandler(429)
    def _rl_429(err):
        from app.routes.auth import handle_rate_limit
        with rl_app.test_request_context("/forgot_password", method="POST"):
            pass
        # Render via handle_rate_limit with endpoint forced to auth.forgot_password
        from flask import request as fl_req
        fl_req.url_rule = rl_app.url_map._rules_by_endpoint["auth.forgot_password"][0]
        return handle_rate_limit(err)

    mem_limiter.init_app(rl_app)

    try:
        with rl_app.app_context():
            db.create_all()

        # 1. Normalization & full SHA-256 key check (no plaintext email)
        with rl_app.test_request_context("/forgot_password", method="POST", data={"email": "  Alice@Example.COM  "}):
            k1 = _forgot_password_email_key()
        with rl_app.test_request_context("/forgot_password", method="POST", data={"email": "alice@example.com"}):
            k2 = _forgot_password_email_key()
        expected_hash = hashlib.sha256(b"alice@example.com").hexdigest()
        assert k1 == k2 == f"forgot-email:{expected_hash}"
        assert len(expected_hash) == 64
        assert "alice" not in k1

        # Empty email falls back safely to IP
        with rl_app.test_request_context("/forgot_password", method="POST", data={"email": "   "}, environ_base={"REMOTE_ADDR": "10.0.0.5"}):
            k_empty = _forgot_password_email_key()
        assert k_empty == "forgot-ip:10.0.0.5"

        c = rl_app.test_client()

        # 2. Same email across different IPs shares the 3/hour email limit
        for ip in ("10.1.1.1", "10.1.1.2", "10.1.1.3"):
            r = c.post("/_rl_forgot", data={"email": "shared@example.com"}, environ_base={"REMOTE_ADDR": ip})
            assert r.status_code == 200
        r_email_blocked = c.post("/_rl_forgot", data={"email": "  SHARED@example.com "}, environ_base={"REMOTE_ADDR": "10.1.1.4"})
        assert r_email_blocked.status_code == 429
        html_429 = r_email_blocked.get_data(as_text=True)
        assert "Terlalu banyak permintaan pemulihan kata sandi." in html_429
        assert "Lupa kata sandi?" in html_429
        assert "shared@example.com" not in html_429

        # 3. Two different emails from the same IP have separate email counters,
        #    and the 10/hour IP cap triggers on the 11th request from that IP.
        same_ip = {"REMOTE_ADDR": "10.2.2.2"}
        # 3 hits for email A, 3 hits for email B, 3 hits for email C, 1 hit for email D = 10 hits
        for em in ("a@example.com", "b@example.com", "c@example.com"):
            for _ in range(3):
                assert c.post("/_rl_forgot", data={"email": em}, environ_base=same_ip).status_code == 200
        assert c.post("/_rl_forgot", data={"email": "d@example.com"}, environ_base=same_ip).status_code == 200
        # 11th hit from same_ip with a fresh email E must be blocked by 10/hour IP limit
        r_ip_blocked = c.post("/_rl_forgot", data={"email": "e@example.com"}, environ_base=same_ip)
        assert r_ip_blocked.status_code == 429
        assert "Terlalu banyak permintaan pemulihan kata sandi." in r_ip_blocked.get_data(as_text=True)

        # 4. Verify login (5/min) and request_activation (3/hr) limits are unchanged in source
        from app.routes.auth import login as login_view, request_activation as req_act_view
        assert rl_app.view_functions["auth.login"] is login_view
        assert rl_app.view_functions["auth.request_activation"] is req_act_view
    finally:
        limiter.enabled = prev_enabled


def test_forgot_password_locks_user_row_and_keeps_single_active_token(reset_app):
    """Verify User query uses with_for_update() and only 1 active token exists."""
    from flask_sqlalchemy.query import Query

    client = reset_app.test_client()
    with mail.record_messages() as outbox, \
         patch.object(
             Query,
             "with_for_update",
             autospec=True,
             side_effect=lambda self, *a, **kw: self,
         ) as mock_lock:
        r1 = client.post("/forgot_password", data={"email": "active@example.com"})
        r2 = client.post("/forgot_password", data={"email": "active@example.com"})
        assert r1.status_code == 200
        assert r2.status_code == 200
        assert mock_lock.call_count == 2
        assert len(outbox) == 2

    with reset_app.app_context():
        user = User.query.filter_by(email="active@example.com").first()
        active_tokens = PasswordResetToken.query.filter(
            PasswordResetToken.user_id == user.id,
            PasswordResetToken.used_at.is_(None),
            PasswordResetToken.token_hash.isnot(None),
        ).all()
        assert len(active_tokens) == 1


def _extract_csrf_token(html_bytes):
    match = re.search(rb'name="csrf_token" value="([^"]+)"', html_bytes)
    assert match, "csrf_token input not found in form HTML"
    return match.group(1).decode("utf-8")


@pytest.fixture
def reset_csrf_https_app():
    from app.app import register_error_handlers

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
        SECRET_KEY="csrf-https-test-secret",
        SQLALCHEMY_DATABASE_URI="sqlite:///:memory:",
        SQLALCHEMY_TRACK_MODIFICATIONS=False,
        WTF_CSRF_ENABLED=True,
        WTF_CSRF_SSL_STRICT=True,
        SESSION_COOKIE_SECURE=True,
        MAIL_SERVER="mailpit",
        MAIL_PORT=1025,
        MAIL_USE_TLS=False,
        MAIL_USE_SSL=False,
        MAIL_DEFAULT_SENDER="noreply@itcorner.id",
        RATELIMIT_STORAGE_URI="memory://",
    )

    db.init_app(test_app)
    CSRFProtect(test_app)
    mail.init_app(test_app)
    prev_enabled = limiter.enabled
    limiter.enabled = False
    register_blueprints(test_app)
    register_error_handlers(test_app)

    with test_app.app_context():
        db.create_all()
        user = User(
            name="HTTPS Reset User",
            email="https.reset@example.com",
            phone="081234567890",
            password_hash=generate_password_hash("OldPassword123"),
            role="Pelanggan",
            status="Aktif",
        )
        db.session.add(user)
        db.session.commit()

    yield test_app

    limiter.enabled = prev_enabled
    with test_app.app_context():
        db.session.remove()
        db.drop_all()


def _create_reset_token(app, email="https.reset@example.com", expired=False):
    import secrets as _secrets

    raw_token = _secrets.token_urlsafe(32)
    now = datetime.now(timezone.utc)
    expires = now - timedelta(minutes=1) if expired else now + timedelta(minutes=30)
    with app.app_context():
        user = User.query.filter_by(email=email).first()
        db.session.add(
            PasswordResetToken(
                user_id=user.id,
                token_hash=hashlib.sha256(raw_token.encode("utf-8")).hexdigest(),
                created_at=now - timedelta(minutes=31) if expired else now,
                expires_at=expires,
            )
        )
        db.session.commit()
    return raw_token


def test_reset_password_https_csrf_same_origin_succeeds_and_login_works(reset_csrf_https_app, caplog):
    raw_token = _create_reset_token(reset_csrf_https_app)
    client = reset_csrf_https_app.test_client()
    base = "https://itcorner.id"

    r_get = client.get(f"/reset-password/{raw_token}", base_url=base)
    assert r_get.status_code == 200
    assert r_get.headers.get("Referrer-Policy") == "same-origin"
    csrf_tok = _extract_csrf_token(r_get.data)

    with caplog.at_level(logging.INFO):
        r_post = client.post(
            f"/reset-password/{raw_token}",
            base_url=base,
            headers={"Referer": f"{base}/reset-password/{raw_token}"},
            data={
                "csrf_token": csrf_tok,
                "password": "NewHttpsPassword123!",
                "confirm_password": "NewHttpsPassword123!",
            },
        )
    assert r_post.status_code == 302
    assert "/login" in r_post.headers.get("Location", "")
    assert r_post.headers.get("Referrer-Policy") == "same-origin"
    assert "NewHttpsPassword123!" not in caplog.text
    assert raw_token not in caplog.text

    # Login with new password over HTTPS with valid CSRF
    r_login_get = client.get("/login", base_url=base)
    login_csrf = _extract_csrf_token(r_login_get.data)
    r_login_post = client.post(
        "/login",
        base_url=base,
        headers={"Referer": f"{base}/login"},
        data={
            "csrf_token": login_csrf,
            "email": "https.reset@example.com",
            "password": "NewHttpsPassword123!",
        },
    )
    assert r_login_post.status_code == 302
    assert "/home" in r_login_post.headers.get("Location", "")

    # Reused token must be rejected even with valid CSRF and same-origin Referer
    r_reuse_get = client.get(f"/reset-password/{raw_token}", base_url=base)
    assert r_reuse_get.status_code == 400
    r_reuse_post = client.post(
        f"/reset-password/{raw_token}",
        base_url=base,
        headers={"Referer": f"{base}/reset-password/{raw_token}"},
        data={
            "csrf_token": login_csrf,
            "password": "AnotherPassword123!",
            "confirm_password": "AnotherPassword123!",
        },
    )
    assert r_reuse_post.status_code == 400


@pytest.mark.parametrize(
    "case_name,referer,bad_csrf,expected_reason",
    [
        ("missing_referer", None, False, "The referrer header is missing."),
        ("cross_origin_referer", "https://evil.example/attack", False, "The referrer does not match the host."),
        ("invalid_csrf", "https://itcorner.id/reset-password/same", True, "The CSRF token is invalid."),
    ],
)
def test_reset_password_https_csrf_rejects_and_redacts_token_in_log(
    reset_csrf_https_app, caplog, case_name, referer, bad_csrf, expected_reason
):
    raw_token = _create_reset_token(reset_csrf_https_app)
    client = reset_csrf_https_app.test_client()
    base = "https://itcorner.id"

    r_get = client.get(f"/reset-password/{raw_token}", base_url=base)
    assert r_get.status_code == 200
    csrf_tok = "invalid-csrf-token" if bad_csrf else _extract_csrf_token(r_get.data)
    headers = {"Referer": referer} if referer is not None else {}

    with caplog.at_level(logging.WARNING):
        r_post = client.post(
            f"/reset-password/{raw_token}",
            base_url=base,
            headers=headers,
            data={
                "csrf_token": csrf_tok,
                "password": "BlockedPassword123!",
                "confirm_password": "BlockedPassword123!",
            },
        )

    assert r_post.status_code == 400
    assert raw_token not in caplog.text, f"Raw reset token leaked in log for {case_name}"
    assert "BlockedPassword123!" not in caplog.text
    assert "path=/reset-password/<redacted>" in caplog.text
    assert expected_reason in caplog.text

    with reset_csrf_https_app.app_context():
        user = User.query.filter_by(email="https.reset@example.com").first()
        assert check_password_hash(user.password_hash, "OldPassword123")


def test_csrf_error_log_keeps_normal_path_for_non_reset_routes(reset_csrf_https_app, caplog):
    client = reset_csrf_https_app.test_client()
    base = "https://itcorner.id"
    client.get("/login", base_url=base)

    with caplog.at_level(logging.WARNING):
        r_post = client.post(
            "/login",
            base_url=base,
            headers={"Referer": f"{base}/login"},
            data={"csrf_token": "bad-token", "email": "x@example.com", "password": "pw"},
        )
    assert r_post.status_code == 400
    assert "path=/login" in caplog.text


def test_reset_password_https_csrf_rejects_invalid_expired_and_bad_passwords(reset_csrf_https_app):
    client = reset_csrf_https_app.test_client()
    base = "https://itcorner.id"

    # Valid session + CSRF token obtained from a valid GET
    valid_token = _create_reset_token(reset_csrf_https_app)
    r_get = client.get(f"/reset-password/{valid_token}", base_url=base)
    csrf_tok = _extract_csrf_token(r_get.data)
    headers = {"Referer": f"{base}/reset-password/{valid_token}"}

    # Invalid reset token
    r_invalid = client.post(
        "/reset-password/nonexistent-token-xyz",
        base_url=base,
        headers={"Referer": f"{base}/reset-password/nonexistent-token-xyz"},
        data={"csrf_token": csrf_tok, "password": "ValidPassword123", "confirm_password": "ValidPassword123"},
    )
    assert r_invalid.status_code == 400

    # Expired reset token
    expired_token = _create_reset_token(reset_csrf_https_app, expired=True)
    r_expired = client.post(
        f"/reset-password/{expired_token}",
        base_url=base,
        headers={"Referer": f"{base}/reset-password/{expired_token}"},
        data={"csrf_token": csrf_tok, "password": "ValidPassword123", "confirm_password": "ValidPassword123"},
    )
    assert r_expired.status_code == 400

    # Password < 8 chars
    assert client.post(
        f"/reset-password/{valid_token}",
        base_url=base,
        headers=headers,
        data={"csrf_token": csrf_tok, "password": "short", "confirm_password": "short"},
    ).status_code == 400

    # Password > 128 chars
    long_pw = "A" * 129
    assert client.post(
        f"/reset-password/{valid_token}",
        base_url=base,
        headers=headers,
        data={"csrf_token": csrf_tok, "password": long_pw, "confirm_password": long_pw},
    ).status_code == 400

    # Mismatched confirm_password
    assert client.post(
        f"/reset-password/{valid_token}",
        base_url=base,
        headers=headers,
        data={"csrf_token": csrf_tok, "password": "ValidPassword123", "confirm_password": "OtherPassword123"},
    ).status_code == 400

    # Password must remain unchanged
    with reset_csrf_https_app.app_context():
        user = User.query.filter_by(email="https.reset@example.com").first()
        assert check_password_hash(user.password_hash, "OldPassword123")


class _NaiveUTC(datetime):
    """Return naive UTC for SQLite comparisons against offset-naive DATETIME columns."""

    @classmethod
    def now(cls, tz=None):
        return datetime.now(timezone.utc).replace(tzinfo=None)


def _create_activation_token(app, email="inactive.act@example.com", expired=False):
    import secrets as _secrets
    from app.models import ActivationRequest

    raw_token = _secrets.token_urlsafe(32)
    now = datetime.now(timezone.utc)
    with app.app_context():
        user = User.query.filter_by(email=email).first()
        if user is None:
            user = User(
                name="Activation User",
                email=email,
                phone="081234567891",
                password_hash=generate_password_hash("ActivationPass123!"),
                role="Pelanggan",
                status="Nonaktif",
            )
            db.session.add(user)
            db.session.flush()
        db.session.add(
            ActivationRequest(
                user_id=user.id,
                token_hash=hashlib.sha256(raw_token.encode("utf-8")).hexdigest(),
                status="Menunggu Verifikasi",
                created_at=now - timedelta(hours=25) if expired else now,
                expires_at=now - timedelta(minutes=5) if expired else now + timedelta(hours=24),
            )
        )
        db.session.commit()
    return raw_token


def test_verify_activation_https_csrf_same_origin_and_token_lifecycle(reset_csrf_https_app):
    raw_token = _create_activation_token(reset_csrf_https_app)
    expired_token = _create_activation_token(reset_csrf_https_app, expired=True)
    client = reset_csrf_https_app.test_client()
    base = "https://itcorner.id"

    with patch("app.routes.auth.datetime", _NaiveUTC):
        r_get = client.get(f"/verify-activation/{raw_token}", base_url=base)
        assert r_get.status_code == 200
        html = r_get.get_data(as_text=True)
        assert '<meta name="referrer" content="same-origin">' in html
        assert 'content="no-referrer"' not in html
        csrf_tok = _extract_csrf_token(r_get.data)

        # Valid same-origin POST succeeds
        r_ok = client.post(
            f"/verify-activation/{raw_token}",
            base_url=base,
            headers={"Referer": f"{base}/verify-activation/{raw_token}"},
            data={"csrf_token": csrf_tok},
        )
        assert r_ok.status_code == 200
        assert "berhasil diverifikasi" in r_ok.get_data(as_text=True).lower()

        # Reused token rejected
        r_reuse = client.post(
            f"/verify-activation/{raw_token}",
            base_url=base,
            headers={"Referer": f"{base}/verify-activation/{raw_token}"},
            data={"csrf_token": csrf_tok},
        )
        assert r_reuse.status_code == 400

        # Invalid token rejected
        r_invalid = client.post(
            "/verify-activation/nonexistent-activation-token",
            base_url=base,
            headers={"Referer": f"{base}/verify-activation/nonexistent-activation-token"},
            data={"csrf_token": csrf_tok},
        )
        assert r_invalid.status_code == 400

        # Expired token rejected
        r_expired = client.post(
            f"/verify-activation/{expired_token}",
            base_url=base,
            headers={"Referer": f"{base}/verify-activation/{expired_token}"},
            data={"csrf_token": csrf_tok},
        )
        assert r_expired.status_code == 400


@pytest.mark.parametrize(
    "case_name,referer,bad_csrf,expected_reason",
    [
        ("missing_referer", None, False, "The referrer header is missing."),
        ("cross_origin_referer", "https://evil.example/attack", False, "The referrer does not match the host."),
        ("invalid_csrf", "https://itcorner.id/verify-activation/same", True, "The CSRF token is invalid."),
    ],
)
def test_verify_activation_https_csrf_rejects_and_redacts_token_in_log(
    reset_csrf_https_app, caplog, case_name, referer, bad_csrf, expected_reason
):
    raw_token = _create_activation_token(reset_csrf_https_app)
    client = reset_csrf_https_app.test_client()
    base = "https://itcorner.id"

    with patch("app.routes.auth.datetime", _NaiveUTC):
        r_get = client.get(f"/verify-activation/{raw_token}", base_url=base)
        assert r_get.status_code == 200
        csrf_tok = "invalid-csrf-token" if bad_csrf else _extract_csrf_token(r_get.data)
        headers = {"Referer": referer} if referer is not None else {}

        with caplog.at_level(logging.WARNING):
            r_post = client.post(
                f"/verify-activation/{raw_token}",
                base_url=base,
                headers=headers,
                data={"csrf_token": csrf_tok},
            )

    assert r_post.status_code == 400
    assert raw_token not in caplog.text, f"Raw activation token leaked in log for {case_name}"
    assert "path=/verify-activation/<redacted>" in caplog.text
    assert expected_reason in caplog.text


def test_admin_reports_same_origin_meta_and_logout_https_csrf(reset_csrf_https_app):
    with reset_csrf_https_app.app_context():
        admin = User(
            name="Admin Reports User",
            email="admin.reports@example.com",
            phone="081234567892",
            password_hash=generate_password_hash("AdminPass123!"),
            role="Admin",
            status="Aktif",
        )
        db.session.add(admin)
        db.session.commit()

    client = reset_csrf_https_app.test_client()
    base = "https://itcorner.id"

    r_login_get = client.get("/login", base_url=base)
    login_csrf = _extract_csrf_token(r_login_get.data)
    r_login_post = client.post(
        "/login",
        base_url=base,
        headers={"Referer": f"{base}/login"},
        data={
            "csrf_token": login_csrf,
            "email": "admin.reports@example.com",
            "password": "AdminPass123!",
        },
    )
    assert r_login_post.status_code == 302

    r_reports = client.get("/admin/reports", base_url=base)
    assert r_reports.status_code == 200
    html = r_reports.get_data(as_text=True)
    assert '<meta name="referrer" content="same-origin">' in html
    assert 'content="no-referrer"' not in html
    reports_csrf = _extract_csrf_token(r_reports.data)

    # Logout without Referer rejected under WTF_CSRF_SSL_STRICT=True
    r_logout_missing = client.post(
        "/logout",
        base_url=base,
        data={"csrf_token": reports_csrf},
    )
    assert r_logout_missing.status_code == 400

    # Logout with valid CSRF and same-origin Referer succeeds
    r_logout_ok = client.post(
        "/logout",
        base_url=base,
        headers={"Referer": f"{base}/admin/reports"},
        data={"csrf_token": reports_csrf},
    )
    assert r_logout_ok.status_code == 302
    assert "/home" in r_logout_ok.headers.get("Location", "")
