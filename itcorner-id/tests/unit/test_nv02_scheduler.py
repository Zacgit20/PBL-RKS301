from datetime import datetime, timedelta, timezone
from decimal import Decimal
import logging
import os
import sys
import threading
from unittest.mock import patch

sys.path.insert(
    0,
    os.path.abspath(os.path.join(os.path.dirname(__file__), "../..")),
)

import pytest
from flask import Flask
from werkzeug.security import generate_password_hash

os.environ.setdefault("FLASK_SECRET_KEY", "unit-test-secret-key-not-for-prod")
os.environ.setdefault("DB_PASSWORD", "unit-test-db-pass")
os.environ.setdefault("REDIS_PASSWORD", "unit-test-redis-pass")

from app.extensions import db
from app.models import (
    Order,
    OrderCancellationRequest,
    OrderItem,
    Payment,
    PaymentProof,
    Product,
    User,
)
from app.utils.manual_expiry_scheduler import (
    DEFAULT_BATCH_SIZE,
    DEFAULT_INTERVAL_SECONDS,
    SCHEDULER_ENABLED_ENV,
    _parse_int_env,
    is_scheduler_enabled,
    main as scheduler_main,
    run_expiry_cycle,
    run_scheduler_loop,
)


@pytest.fixture
def sched_app():
    test_app = Flask(__name__)
    test_app.config.update(
        TESTING=True,
        SECRET_KEY="unit-test-secret-key",
        SQLALCHEMY_DATABASE_URI="sqlite:///:memory:",
        SQLALCHEMY_TRACK_MODIFICATIONS=False,
    )
    db.init_app(test_app)
    with test_app.app_context():
        db.create_all()
        user = User(
            name="Sched User",
            email="sched.secret@example.com",
            phone="081234567890",
            password_hash=generate_password_hash("Password123!"),
            role="Pelanggan",
            status="Aktif",
        )
        product = Product(
            sku="ITC-SCH-01",
            name="Mouse Scheduler Test",
            category="Aksesori",
            price_num=Decimal("100000.00"),
            stock=10,
            specs="Test",
            image="uploads/products/test.jpg",
            is_active=True,
        )
        db.session.add_all([user, product])
        db.session.commit()
    yield test_app
    with test_app.app_context():
        db.session.remove()
        db.drop_all()


def _seed(app, oid, method, order_status="Menunggu Pembayaran", payment_status="Menunggu Pembayaran", age_hours=25, pending_proof=False, pending_cancel=False):
    now = datetime.now(timezone.utc).replace(tzinfo=None)
    created_at = now - timedelta(hours=age_hours)
    with app.app_context():
        user = User.query.first()
        prod = Product.query.first()
        order = Order(
            id=oid,
            user_id=user.id,
            total_amount=Decimal("100000.00"),
            shipping_fee=Decimal("0.00"),
            status=order_status,
            recipient_name=user.name,
            recipient_phone=user.phone,
            shipping_address="Jl. Uji No. 1",
            province="Kepulauan Riau",
            city="Batam",
            district="Batam Kota",
            postal_code="29444",
            created_at=created_at,
        )
        db.session.add(order)
        db.session.flush()
        db.session.add(OrderItem(order_id=order.id, product_id=prod.id, quantity=1, price_at_purchase=Decimal("100000.00")))
        payment = Payment(
            id=f"PAY-{oid}",
            user_id=user.id,
            order_id=order.id,
            amount_num=Decimal("100000.00"),
            method=method,
            status=payment_status,
            payment_date=created_at,
        )
        db.session.add(payment)
        db.session.flush()
        if pending_proof:
            db.session.add(PaymentProof(
                payment_id=payment.id,
                filename=f"proof-{oid}.jpg",
                review_status="Menunggu",
                uploaded_at=created_at + timedelta(hours=1),
            ))
        if pending_cancel:
            db.session.add(OrderCancellationRequest(
                order_id=order.id,
                user_id=user.id,
                reason_category="Lainnya",
                reason_detail="Menunggu admin",
                previous_order_status=order_status,
                status="Menunggu Persetujuan",
            ))
        db.session.commit()


def test_scheduler_cycle_expires_only_eligible_manual_orders_idempotently(sched_app, caplog):
    _seed(sched_app, "ORD-SCH-BCA", "Transfer BCA", age_hours=25)
    _seed(sched_app, "ORD-SCH-MDR", "Transfer Mandiri", age_hours=26)
    _seed(sched_app, "ORD-SCH-BRI", "Transfer BRI", age_hours=30)
    _seed(sched_app, "ORD-SCH-FRESH", "Transfer BCA", age_hours=23)
    _seed(sched_app, "ORD-SCH-MID", "Midtrans Snap", age_hours=28)
    _seed(sched_app, "ORD-SCH-PROOF", "Transfer BCA", age_hours=28, pending_proof=True)
    _seed(sched_app, "ORD-SCH-CANCEL", "Transfer Mandiri", age_hours=28, pending_cancel=True)

    with caplog.at_level(logging.INFO):
        r1 = run_expiry_cycle(sched_app, batch_size=2, process_lock=threading.Lock())
        r2 = run_expiry_cycle(sched_app, batch_size=2, process_lock=threading.Lock())

    assert r1["status"] == "ok"
    assert r1["expired"] == 3
    assert r2["status"] == "ok"
    assert r2["expired"] == 0

    with sched_app.app_context():
        assert db.session.get(Order, "ORD-SCH-BCA").status == "Dibatalkan"
        assert db.session.get(Order, "ORD-SCH-MDR").status == "Dibatalkan"
        assert db.session.get(Order, "ORD-SCH-BRI").status == "Dibatalkan"
        assert db.session.get(Order, "ORD-SCH-FRESH").status == "Menunggu Pembayaran"
        assert db.session.get(Order, "ORD-SCH-MID").status == "Menunggu Pembayaran"
        assert db.session.get(Order, "ORD-SCH-PROOF").status == "Menunggu Pembayaran"
        assert db.session.get(Order, "ORD-SCH-CANCEL").status == "Menunggu Pembayaran"
        # 3 order masing-masing qty 1 dipulihkan tepat sekali (10 -> 13).
        assert Product.query.first().stock == 13

    assert "sched.secret@example.com" not in caplog.text


def test_scheduler_skips_overlapping_cycle(sched_app):
    busy_lock = threading.Lock()
    busy_lock.acquire()
    try:
        with patch("app.utils.manual_expiry_scheduler.expire_stale_manual_orders") as mock_exp:
            res = run_expiry_cycle(sched_app, process_lock=busy_lock)
        assert res["status"] == "skipped_locked"
        mock_exp.assert_not_called()
    finally:
        busy_lock.release()


def test_scheduler_loop_recovers_after_cycle_exception(sched_app, caplog):
    _seed(sched_app, "ORD-SCH-REC", "Transfer BCA", age_hours=26)
    calls = {"n": 0}

    def flaky_expire(batch_size=50, now=None):
        calls["n"] += 1
        if calls["n"] == 1:
            raise RuntimeError("simulated transient db error")
        from app.utils.cancellations import expire_stale_manual_orders as real_fn
        return real_fn(batch_size=batch_size, now=now)

    with caplog.at_level(logging.INFO):
        with patch("app.utils.manual_expiry_scheduler.expire_stale_manual_orders", side_effect=flaky_expire):
            results = run_scheduler_loop(
                sched_app,
                interval_seconds=1,
                batch_size=10,
                max_cycles=2,
                stop_event=threading.Event(),
                process_lock=threading.Lock(),
            )

    assert [r["status"] for r in results] == ["failed", "ok"]
    assert results[1]["expired"] == 1
    assert "MANUAL PAYMENT EXPIRY SCHEDULER CYCLE FAILED: error_type=RuntimeError" in caplog.text
    with sched_app.app_context():
        assert db.session.get(Order, "ORD-SCH-REC").status == "Dibatalkan"
        assert Product.query.first().stock == 11


def test_scheduler_env_parsing_bounds(monkeypatch):
    monkeypatch.setenv("MANUAL_EXPIRY_INTERVAL_SECONDS", "invalid")
    assert _parse_int_env("MANUAL_EXPIRY_INTERVAL_SECONDS", DEFAULT_INTERVAL_SECONDS, minimum=60) == 900
    monkeypatch.setenv("MANUAL_EXPIRY_INTERVAL_SECONDS", "10")
    assert _parse_int_env("MANUAL_EXPIRY_INTERVAL_SECONDS", DEFAULT_INTERVAL_SECONDS, minimum=60) == 60
    monkeypatch.setenv("MANUAL_EXPIRY_BATCH_SIZE", "9999")
    assert _parse_int_env("MANUAL_EXPIRY_BATCH_SIZE", DEFAULT_BATCH_SIZE, minimum=1, maximum=500) == 500


@pytest.mark.parametrize("raw_val", [None, "", "false", "0", "no", "off", "maybe"])
def test_scheduler_opt_in_default_disabled(monkeypatch, caplog, raw_val):
    if raw_val is None:
        monkeypatch.delenv(SCHEDULER_ENABLED_ENV, raising=False)
    else:
        monkeypatch.setenv(SCHEDULER_ENABLED_ENV, raw_val)

    assert is_scheduler_enabled() is False
    with caplog.at_level(logging.INFO):
        with patch("app.utils.manual_expiry_scheduler.run_scheduler_loop") as mock_loop:
            code = scheduler_main([])
    assert code == 0
    mock_loop.assert_not_called()
    assert "MANUAL PAYMENT EXPIRY SCHEDULER DISABLED" in caplog.text


@pytest.mark.parametrize("raw_val", ["true", "TRUE", "1", "yes", "on"])
def test_scheduler_opt_in_accepts_explicit_truthy(monkeypatch, raw_val):
    monkeypatch.setenv(SCHEDULER_ENABLED_ENV, raw_val)
    assert is_scheduler_enabled() is True


def test_docker_compose_scheduler_is_opt_in_profile_and_disabled_by_default():
    compose_path = os.path.abspath(
        os.path.join(os.path.dirname(__file__), "../../docker-compose.yml")
    )
    content = open(compose_path, encoding="utf-8").read()
    assert 'profiles: ["scheduler"]' in content
    assert "MANUAL_EXPIRY_SCHEDULER_ENABLED: ${MANUAL_EXPIRY_SCHEDULER_ENABLED:-false}" in content
    assert "MANUAL_EXPIRY_INTERVAL_SECONDS: ${MANUAL_EXPIRY_INTERVAL_SECONDS:-900}" in content
    assert "restart: on-failure" in content
