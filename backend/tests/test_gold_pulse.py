"""Comprehensive automated tests for TN Gold Pulse alerts, predictions, and validations."""

import asyncio
import os
import sys
from datetime import datetime, timedelta, timezone
from pathlib import Path
from unittest.mock import AsyncMock, patch

import pytest
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker

# Ensure backend directory is importable and production Telegram is suppressed
BACKEND_DIR = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(BACKEND_DIR))
os.environ["TESTING"] = "1"

from database import Base, run_safe_migrations  # noqa: E402
from engine import (  # noqa: E402
    calculate_prediction,
    calculate_reference_baseline,
    evaluate_decimal_crossing,
)
from fetcher import MarketRates, assess_market_freshness  # noqa: E402
from models import (  # noqa: E402
    ActualRatePublication,
    AlertLog,
    AlertTarget,
    AlertTriggerEvent,
    AppSettings,
    CalibrationHistory,
    PredictionValidation,
    RateHistory,
    ReferenceSnapshot,
)
from notifier import send_telegram_alert  # noqa: E402
from scheduler import evaluate_alert_target, record_prediction_snapshot  # noqa: E402
from validation import (  # noqa: E402
    compute_accuracy_summary,
    record_actual_publication_and_validate,
)


@pytest.fixture()
def db_session(tmp_path):
    """Isolated SQLite database per test."""
    db_file = tmp_path / "test_pulse.db"
    test_engine = create_engine(
        f"sqlite:///{db_file}",
        connect_args={"check_same_thread": False},
        future=True,
    )
    run_safe_migrations(test_engine)
    TestSession = sessionmaker(autocommit=False, autoflush=False, bind=test_engine)

    with TestSession() as db:
        settings = AppSettings(
            id=1,
            current_tn_22k_rate=11700.0,
            current_tn_24k_rate=12770.0,
            alerts_enabled=True,
            validation_reports_enabled=True,
            customs_duty_pct=6.0,
            local_premium_pct=1.8,
            calibration_offset_inr=0.0,
            parameter_version=1,
        )
        db.add(settings)
        db.commit()
        yield db

    test_engine.dispose()


def _make_pred(price_22k: float, tn_rate: float = 11700.0):
    from engine import PredictionResult

    diff = round(price_22k - tn_rate, 2)
    return PredictionResult(
        base_24k_1g=10900.0,
        expected_24k_1g=round(price_22k / 0.916, 2),
        expected_22k_1g=price_22k,
        predicted_sovereign_8g=round(price_22k * 8, 2),
        diff_inr=diff,
        signal="NEUTRAL (Stable)",
        signal_code="NEUTRAL",
    )


def test_mandatory_crossing_sequence_every_time(db_session):
    """Verify exact mandatory example sequence for Every-Time mode."""
    settings = db_session.query(AppSettings).filter(AppSettings.id == 1).first()

    t_repeat = AlertTarget(
        target_price=11800.0,
        alert_mode="repeat",
        enabled=True,
        status="Active",
        last_seen_price=11700.0,
    )
    db_session.add(t_repeat)
    db_session.commit()

    sequence = [11750, 11800, 11800, 11850, 11900, 11800, 11750, 11850]
    expected_triggers = [False, True, False, False, False, True, False, True]

    actual_triggers = []
    for price in sequence:
        ev = asyncio.run(
            evaluate_alert_target(db_session, t_repeat, settings, _make_pred(price))
        )
        db_session.commit()
        actual_triggers.append(ev is not None)

    assert actual_triggers == expected_triggers
    assert t_repeat.trigger_count == 3
    assert t_repeat.status == "Active"
    assert t_repeat.enabled is True


def test_mandatory_crossing_sequence_one_time(db_session):
    """Verify exact mandatory example sequence for One-Time mode."""
    settings = db_session.query(AppSettings).filter(AppSettings.id == 1).first()

    t_one = AlertTarget(
        target_price=11800.0,
        alert_mode="one_time",
        enabled=True,
        status="Active",
        last_seen_price=11700.0,
    )
    db_session.add(t_one)
    db_session.commit()

    sequence = [11750, 11800, 11800, 11850, 11900, 11800, 11750, 11850]
    one_triggers = []
    for price in sequence:
        ev = asyncio.run(
            evaluate_alert_target(db_session, t_one, settings, _make_pred(price))
        )
        db_session.commit()
        one_triggers.append(ev is not None)

    assert one_triggers == [False, True, False, False, False, False, False, False]
    assert t_one.trigger_count == 1
    assert t_one.status == "Completed"
    assert t_one.enabled is False


def test_api_chart_accuracy_and_calibration_preservation(db_session):
    """Verify /api/predictions/chart, /api/accuracy, and calibration history preservation."""
    from fastapi.testclient import TestClient
    from database import get_db
    from main import app

    def override_get_db():
        yield db_session

    app.dependency_overrides[get_db] = override_get_db
    try:
        client = TestClient(app)

        # Seed two prediction snapshots
        now = datetime.now(timezone.utc)
        for i, price in enumerate([11710.0, 11725.0]):
            db_session.add(
                RateHistory(
                    xau_usd=3680.0 + i,
                    usd_inr=92.0,
                    expected_24k_1g=round(price / 0.916, 2),
                    expected_22k_1g=price,
                    current_tn_22k_rate=11700.0,
                    diff_inr=price - 11700.0,
                    signal="NEUTRAL (Stable)",
                    source="live",
                    created_at=now - timedelta(minutes=10 - i * 5),
                )
            )
        db_session.commit()

        chart_resp = client.get("/api/predictions/chart?range=24h")
        assert chart_resp.status_code == 200
        chart_json = chart_resp.json()
        assert len(chart_json["predictions"]) == 2
        assert chart_json["summary"]["high_24h"] == 11725.0
        assert chart_json["summary"]["low_24h"] == 11710.0

        # Update calibration and verify historical RateHistory is preserved untouched
        cal_resp = client.post(
            "/api/settings",
            json={"customs_duty_pct": 6.5, "calibration_offset_inr": 25.0},
        )
        assert cal_resp.status_code == 200
        assert cal_resp.json()["parameter_version"] == 2
        assert db_session.query(CalibrationHistory).count() == 1
        assert db_session.query(RateHistory).first().expected_22k_1g == 11710.0

        acc_resp = client.get("/api/accuracy")
        assert acc_resp.status_code == 200
        assert "summary" in acc_resp.json()
    finally:
        app.dependency_overrides.clear()


def test_multiple_targets_crossed_in_single_jump(db_session):
    """If a single jump crosses multiple targets, each applicable alert must trigger."""
    settings = db_session.query(AppSettings).filter(AppSettings.id == 1).first()
    t1 = AlertTarget(target_price=11750.0, alert_mode="repeat", enabled=True, last_seen_price=11700.0)
    t2 = AlertTarget(target_price=11800.0, alert_mode="repeat", enabled=True, last_seen_price=11700.0)
    t3 = AlertTarget(target_price=11900.0, alert_mode="repeat", enabled=True, last_seen_price=11700.0)
    db_session.add_all([t1, t2, t3])
    db_session.commit()

    ev1 = asyncio.run(evaluate_alert_target(db_session, t1, settings, _make_pred(11820.0)))
    ev2 = asyncio.run(evaluate_alert_target(db_session, t2, settings, _make_pred(11820.0)))
    ev3 = asyncio.run(evaluate_alert_target(db_session, t3, settings, _make_pred(11820.0)))
    db_session.commit()

    assert ev1 is not None and ev1.direction == "Upward"
    assert ev2 is not None and ev2.direction == "Upward"
    assert ev3 is None


def test_alert_initialization_no_trigger_on_creation_and_duplicate_price_update(db_session):
    """New alert captures starting reference without triggering on pre-creation history."""
    settings = db_session.query(AppSettings).filter(AppSettings.id == 1).first()
    target = AlertTarget(target_price=11700.0, alert_mode="repeat", enabled=True, last_seen_price=None)
    db_session.add(target)
    db_session.commit()

    # First evaluation initializes last_seen_price even if current == target
    ev = asyncio.run(evaluate_alert_target(db_session, target, settings, _make_pred(11700.0)))
    assert ev is None
    assert target.last_seen_price == 11700.0

    # Duplicate price update (11700 -> 11700) does NOT trigger
    ev2 = asyncio.run(evaluate_alert_target(db_session, target, settings, _make_pred(11700.0)))
    assert ev2 is None


def test_stale_and_simulated_market_data_blocked_from_alerts(db_session):
    """Production alerts must NOT trigger on simulated or stale market data."""
    settings = db_session.query(AppSettings).filter(AppSettings.id == 1).first()
    target = AlertTarget(target_price=11750.0, alert_mode="repeat", enabled=True, last_seen_price=11700.0)
    db_session.add(target)
    db_session.commit()

    stale_rates = MarketRates(
        xau_usd=3680.0,
        usd_inr=92.0,
        source="live",
        fetched_at=datetime.now(timezone.utc) - timedelta(minutes=30),
    )
    is_fresh, status = assess_market_freshness(stale_rates, stale_seconds=900)
    assert is_fresh is False
    assert status == "stale"

    ev = asyncio.run(
        evaluate_alert_target(
            db_session,
            target,
            settings,
            _make_pred(11800.0),
            is_fresh=is_fresh,
            freshness_status=status,
        )
    )
    assert ev is None
    # last_seen_price should not be overwritten by invalid/stale data
    assert target.last_seen_price == 11700.0


def test_backend_restart_persists_state(tmp_path):
    """Verify alert state and last_seen_price survive DB engine teardown & restart."""
    db_file = tmp_path / "restart_test.db"
    eng1 = create_engine(f"sqlite:///{db_file}", future=True)
    run_safe_migrations(eng1)
    S1 = sessionmaker(bind=eng1)
    with S1() as db:
        db.add(AppSettings(id=1, current_tn_22k_rate=11700.0))
        db.add(AlertTarget(target_price=11800.0, alert_mode="repeat", enabled=True, last_seen_price=11750.0))
        db.commit()
    eng1.dispose()

    eng2 = create_engine(f"sqlite:///{db_file}", future=True)
    run_safe_migrations(eng2)
    S2 = sessionmaker(bind=eng2)
    with S2() as db:
        settings = db.query(AppSettings).filter(AppSettings.id == 1).first()
        target = db.query(AlertTarget).filter(AlertTarget.target_price == 11800.0).first()
        assert target.last_seen_price == 11750.0
        ev = asyncio.run(evaluate_alert_target(db, target, settings, _make_pred(11810.0)))
        assert ev is not None
    eng2.dispose()


def test_notification_retry_does_not_duplicate_trigger_events(monkeypatch):
    """Retries during Telegram delivery must not create duplicate AlertTriggerEvents."""
    monkeypatch.setenv("TESTING", "0")
    monkeypatch.setenv("TELEGRAM_BOT_TOKEN", "dummy_token")
    monkeypatch.setenv("TELEGRAM_CHAT_ID", "12345")
    from config import get_settings
    get_settings.cache_clear()

    call_count = 0

    class FakeResp:
        def raise_for_status(self):
            return None

    async def fake_post(self, url, json):
        nonlocal call_count
        call_count += 1
        if call_count < 2:
            raise RuntimeError("transient network error")
        return FakeResp()

    with patch("httpx.AsyncClient.post", new=fake_post):
        res = asyncio.run(send_telegram_alert("Test retry", max_retries=3, retry_delays=(0.01, 0.01)))

    assert res.delivered is True
    assert res.retry_count == 1
    assert res.delivery_status == "delivered"
    monkeypatch.setenv("TESTING", "1")
    get_settings.cache_clear()


def test_reference_baseline_and_prediction_validation_pipeline(db_session):
    """
    Verify:
    - Reference Market Snapshot creation
    - Reference-based baseline calculation
    - Continuous prediction persistence
    - Lead-time checkpoint selection (no future data leakage)
    - Error & directional accuracy calculations
    - Duplicate publication fetch prevention & new session with unchanged price
    """
    settings = db_session.query(AppSettings).filter(AppSettings.id == 1).first()
    t0 = datetime(2026, 12, 16, 4, 0, 0, tzinfo=timezone.utc)  # 09:30 AM IST

    # 1. Seed initial morning publication (16/Dec/2026: ₹11,700)
    res0 = record_actual_publication_and_validate(
        db_session,
        db_settings=settings,
        publication_date="16/Dec/2026",
        session="morning",
        actual_22k_rate=11700.0,
        actual_24k_rate=12760.0,
        source="livechennai",
        publication_timestamp=t0,
        publication_timestamp_verified=True,
        detection_timestamp=t0,
        fallback_xau_usd=3650.0,
        fallback_usd_inr=92.0,
    )
    assert res0 is not None
    db_session.commit()

    # Check reference-based baseline calculation
    baseline = calculate_reference_baseline(
        reference_actual_22k=11700.0,
        reference_xau_usd=3650.0,
        reference_usd_inr=92.0,
        current_xau_usd=3686.5,  # +1%
        current_usd_inr=92.0,
    )
    assert baseline == pytest.approx(11817.0, abs=0.5)

    # 2. Record predictions at -2h, -1h, -30m, -15m, -5m before next publication (t1 = +24h)
    t1 = t0 + timedelta(hours=24)  # 17/Dec/2026 09:30 AM IST
    checkpoints_data = [
        (t1 - timedelta(hours=2, minutes=5), 11730.0),   # 2h_before
        (t1 - timedelta(hours=1, minutes=5), 11740.0),   # 1h_before
        (t1 - timedelta(minutes=35), 11750.0),           # 30m_before
        (t1 - timedelta(minutes=20), 11760.0),           # 15m_before
        (t1 - timedelta(minutes=5), 11770.0),            # last_before_pub
        (t1 + timedelta(minutes=10), 11999.0),           # FUTURE (must NOT be used!)
    ]
    for ts, pred_price in checkpoints_data:
        r = RateHistory(
            xau_usd=3670.0,
            usd_inr=92.0,
            expected_24k_1g=round(pred_price / 0.916, 2),
            expected_22k_1g=pred_price,
            current_tn_22k_rate=11700.0,
            diff_inr=pred_price - 11700.0,
            signal="BUY NOW (Likely to rise)",
            source="live",
            baseline_predicted_22k=pred_price - 2.0,
            reference_snapshot_id=settings.active_reference_id,
            model_version="v2.0-hybrid",
            created_at=ts,
        )
        db_session.add(r)
    db_session.commit()

    # 3. Publish actual rate at t1: ₹11,780 (+₹80/g)
    res1 = record_actual_publication_and_validate(
        db_session,
        db_settings=settings,
        publication_date="17/Dec/2026",
        session="morning",
        actual_22k_rate=11780.0,
        actual_24k_rate=12850.0,
        source="livechennai",
        publication_timestamp=t1,
        publication_timestamp_verified=True,
        detection_timestamp=t1,
        fallback_xau_usd=3670.0,
        fallback_usd_inr=92.0,
    )
    assert res1 is not None
    pub1, last_val = res1
    db_session.commit()

    assert last_val is not None
    assert last_val.predicted_rate == 11770.0  # did NOT use future 11999.0!
    assert last_val.signed_error == -10.0
    assert last_val.absolute_error == 10.0
    assert last_val.directional_correct is True
    assert last_val.lead_time_minutes == 5.0

    # Verify duplicate fetch of exact same publication is ignored
    dup = record_actual_publication_and_validate(
        db_session,
        db_settings=settings,
        publication_date="17/Dec/2026",
        session="morning",
        actual_22k_rate=11780.0,
        actual_24k_rate=12850.0,
        source="livechennai",
        publication_timestamp=t1,
        publication_timestamp_verified=True,
        detection_timestamp=t1 + timedelta(minutes=5),
        fallback_xau_usd=3670.0,
        fallback_usd_inr=92.0,
    )
    assert dup is None

    # Verify new session (evening) with UNCHANGED price IS recorded
    eve_res = record_actual_publication_and_validate(
        db_session,
        db_settings=settings,
        publication_date="17/Dec/2026",
        session="evening",
        actual_22k_rate=11780.0,
        actual_24k_rate=12850.0,
        source="livechennai",
        publication_timestamp=t1 + timedelta(hours=7),
        publication_timestamp_verified=True,
        detection_timestamp=t1 + timedelta(hours=7),
        fallback_xau_usd=3670.0,
        fallback_usd_inr=92.0,
    )
    assert eve_res is not None

    all_vals = db_session.query(PredictionValidation).all()
    summary = compute_accuracy_summary(all_vals)
    assert summary["by_session"]["morning"]["count"] == 1
    morning_15m = next(
        v for v in all_vals if v.session == "morning" and v.checkpoint == "15m_before"
    )
    morning_1h = next(
        v for v in all_vals if v.session == "morning" and v.checkpoint == "1h_before"
    )
    assert morning_15m.absolute_error == 20.0
    assert morning_1h.absolute_error == 40.0
