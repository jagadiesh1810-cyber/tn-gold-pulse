"""FastAPI entrypoint for TN Gold Pulse."""

import logging
from contextlib import asynccontextmanager
from datetime import datetime, timedelta, timezone
from zoneinfo import ZoneInfo

from fastapi import Depends, FastAPI, HTTPException, Query
from fastapi.middleware.cors import CORSMiddleware
from sqlalchemy.orm import Session

from config import get_settings
from database import get_db, init_db
from engine import calculate_prediction, calculate_reference_baseline
from fetcher import (
    assess_market_freshness,
    fetch_chennai_gold_rate,
    fetch_market_rates,
    infer_session_from_ist,
)
from models import (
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
from notifier import send_telegram_alert
from scheduler import (
    poll_and_evaluate_rates,
    record_prediction_snapshot,
    start_scheduler,
    stop_scheduler,
    sync_chennai_board_if_needed,
)
from schemas import (
    ActualPublicationOut,
    AlertTargetCreate,
    AlertTargetOut,
    AlertTargetUpdate,
    CalibrationHistoryOut,
    DashboardResponse,
    PredictionBreakdown,
    SettingsOut,
    SettingsUpdate,
    TestAlertResponse,
    ValidationOut,
)
from validation import compute_accuracy_summary, record_actual_publication_and_validate

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s [%(levelname)s] %(name)s: %(message)s",
)

app_config = get_settings()
IST = ZoneInfo("Asia/Kolkata")


@asynccontextmanager
async def lifespan(_app: FastAPI):
    """Initialize DB tables & safe migrations, run initial poll, and start scheduler."""
    init_db()
    # One-time repair if 17/12/2026 morning anchor was skewed by GC=F futures basis
    from database import SessionLocal
    from engine import PURITY_22K_FACTOR, TROY_OUNCE_TO_GRAMS
    from fetcher import fetch_historical_spot_near

    with SessionLocal() as db:
        s = db.query(AppSettings).filter(AppSettings.id == 1).first()
        already_fixed = (
            db.query(CalibrationHistory)
            .filter(CalibrationHistory.reason == "spot_fix_17dec")
            .first()
        )
        if (
            s is not None
            and s.chennai_last_updated == "17/12/2026 9:40:55 AM"
            and not already_fixed
        ):
            rates = await fetch_market_rates(force_refresh=True)
            _, hist_inr = await fetch_historical_spot_near(
                datetime(2026, 12, 17, 4, 10, 55, tzinfo=timezone.utc)
            )
            anchor_inr = hist_inr or rates.usd_inr
            base_24k = (rates.xau_usd / TROY_OUNCE_TO_GRAMS) * anchor_inr
            landed_24k = (
                base_24k
                * (1.0 + s.customs_duty_pct / 100.0)
                * (1.0 + s.local_premium_pct / 100.0)
            )
            target_24k = s.current_tn_24k_rate or (s.current_tn_22k_rate / PURITY_22K_FACTOR)
            new_offset = round(target_24k - landed_24k, 2)
            s.calibration_offset_inr = new_offset
            s.parameter_version = (s.parameter_version or 1) + 1
            db.add(
                CalibrationHistory(
                    version=s.parameter_version,
                    customs_duty_pct=s.customs_duty_pct,
                    local_premium_pct=s.local_premium_pct,
                    calibration_offset_inr=new_offset,
                    reason="spot_fix_17dec",
                )
            )
            db.commit()

    await poll_and_evaluate_rates()
    start_scheduler()
    try:
        yield
    finally:
        stop_scheduler()


app = FastAPI(
    title="TN Gold Pulse API",
    description="Tamil Nadu (Chennai MJDMA) 22K & 24K Gold Rate Prediction API",
    version="2.0.0",
    lifespan=lifespan,
)

origins = (
    ["*"]
    if app_config.cors_origins.strip() == "*"
    else [o.strip() for o in app_config.cors_origins.split(",") if o.strip()]
)

app.add_middleware(
    CORSMiddleware,
    allow_origins=origins,
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)


def _iso_utc(dt: datetime | None) -> str | None:
    if dt is None:
        return None
    if dt.tzinfo is None:
        dt = dt.replace(tzinfo=timezone.utc)
    return dt.astimezone(timezone.utc).isoformat()


def _settings_out(db_settings: AppSettings) -> SettingsOut:
    out = SettingsOut.model_validate(db_settings)
    cfg = get_settings()
    out.telegram_configured = bool(
        cfg.telegram_bot_token.strip() and cfg.telegram_chat_id.strip()
    )
    return out


def _get_or_404_settings(db: Session) -> AppSettings:
    settings_row = db.query(AppSettings).filter(AppSettings.id == 1).first()
    if not settings_row:
        raise HTTPException(status_code=404, detail="Settings not initialized")
    return settings_row


@app.get("/api/health")
async def health_check() -> dict[str, str]:
    """Simple health check endpoint."""
    return {"status": "ok", "service": "tn-gold-pulse"}


@app.api_route("/api/poll", methods=["GET", "POST"])
async def trigger_poll() -> dict[str, str]:
    """Trigger an immediate market poll, DB snapshot save, and alert evaluation."""
    await poll_and_evaluate_rates()
    return {
        "status": "ok",
        "service": "tn-gold-pulse",
        "polled_at": datetime.now(timezone.utc).isoformat(),
    }


@app.get("/api/dashboard", response_model=DashboardResponse)
async def get_dashboard(
    force: bool = False,
    db: Session = Depends(get_db),
) -> DashboardResponse:
    """Return live/fallback rates, 22K/24K predictions, Buy/Wait signal, and alert logs."""
    db_settings = _get_or_404_settings(db)
    rates = await fetch_market_rates(force_refresh=force)
    _is_fresh, freshness_status = assess_market_freshness(
        rates, stale_seconds=app_config.stale_data_seconds
    )

    if await sync_chennai_board_if_needed(db, db_settings, rates, force_refresh=force):
        db.commit()
        db.refresh(db_settings)

    board = await fetch_chennai_gold_rate(force_refresh=False)
    yesterday_22k = board.yesterday_22k_1g if board else None
    today_vs_yesterday = (
        round(db_settings.current_tn_22k_rate - yesterday_22k, 2)
        if yesterday_22k is not None
        else None
    )

    pred = calculate_prediction(
        xau_usd=rates.xau_usd,
        usd_inr=rates.usd_inr,
        current_tn_22k_rate=db_settings.current_tn_22k_rate,
        customs_duty_pct=db_settings.customs_duty_pct,
        local_premium_pct=db_settings.local_premium_pct,
        calibration_offset_inr=db_settings.calibration_offset_inr,
    )

    baseline_22k: float | None = None
    if db_settings.active_reference_id:
        ref = (
            db.query(ReferenceSnapshot)
            .filter(ReferenceSnapshot.id == db_settings.active_reference_id)
            .first()
        )
        if ref is not None:
            baseline_22k = calculate_reference_baseline(
                reference_actual_22k=ref.actual_22k_rate,
                reference_xau_usd=ref.xau_usd,
                reference_usd_inr=ref.usd_inr,
                current_xau_usd=rates.xau_usd,
                current_usd_inr=rates.usd_inr,
            )

    if force and rates.xau_usd > 0 and rates.usd_inr > 0:
        latest_snap = (
            db.query(RateHistory).order_by(RateHistory.created_at.desc()).first()
        )
        should_save = True
        if latest_snap is not None:
            snap_ts = latest_snap.created_at
            if snap_ts.tzinfo is None:
                snap_ts = snap_ts.replace(tzinfo=timezone.utc)
            if (datetime.now(timezone.utc) - snap_ts).total_seconds() < 60:
                should_save = False
        if should_save:
            record_prediction_snapshot(
                db,
                db_settings,
                rates,
                pred,
                freshness_status=freshness_status,
                target_date=datetime.now(IST).strftime("%d/%b/%Y"),
                target_session=infer_session_from_ist(datetime.now(timezone.utc)),
            )
            db.commit()

    alert_targets = (
        db.query(AlertTarget).order_by(AlertTarget.target_price.desc()).all()
    )
    recent_alerts = (
        db.query(AlertLog).order_by(AlertLog.created_at.desc()).limit(10).all()
    )
    rate_history = (
        db.query(RateHistory).order_by(RateHistory.created_at.desc()).limit(24).all()
    )

    return DashboardResponse(
        prediction=PredictionBreakdown(
            xau_usd=rates.xau_usd,
            usd_inr=rates.usd_inr,
            base_24k_1g=pred.base_24k_1g,
            expected_24k_1g=pred.expected_24k_1g,
            expected_22k_1g=pred.expected_22k_1g,
            predicted_sovereign_8g=pred.predicted_sovereign_8g,
            baseline_predicted_22k=baseline_22k,
            current_tn_22k_rate=db_settings.current_tn_22k_rate,
            diff_inr=pred.diff_inr,
            signal=pred.signal,
            signal_code=pred.signal_code,
            data_source=rates.source,
            data_freshness_status=freshness_status,
            chennai_last_updated=db_settings.chennai_last_updated,
            yesterday_tn_22k_rate=yesterday_22k,
            yesterday_date=board.yesterday_date if board else "",
            today_vs_yesterday_22k=today_vs_yesterday,
            xau_change_pct=rates.xau_change_pct,
            fetched_at=rates.fetched_at,
        ),
        settings=_settings_out(db_settings),
        alert_targets=alert_targets,
        recent_alerts=recent_alerts,
        rate_history=list(reversed(rate_history)),
        chennai_history=[
            {
                "date": row.date,
                "rate_24k_1g": row.rate_24k_1g,
                "rate_24k_8g": row.rate_24k_8g,
                "rate_22k_1g": row.rate_22k_1g,
                "rate_22k_8g": row.rate_22k_8g,
                "change_22k_1g": row.change_22k_1g,
            }
            for row in (board.history if board else ())
        ],
    )


@app.post("/api/settings", response_model=SettingsOut)
async def update_settings(
    payload: SettingsUpdate,
    db: Session = Depends(get_db),
) -> SettingsOut:
    """
    Update calibration, tax percentages, current TN 22K rate, and alert toggles.
    Preserves historical predictions and records CalibrationHistory & manual publications.
    """
    db_settings = _get_or_404_settings(db)
    update_data = payload.model_dump(exclude_unset=True)

    prev_rate = db_settings.current_tn_22k_rate
    cal_changed = any(
        k in update_data and getattr(db_settings, k) != update_data[k]
        for k in ("customs_duty_pct", "local_premium_pct", "calibration_offset_inr")
    )

    # If user manually entered a new actual TN 22K rate, preserve prior predictions & validate
    if (
        "current_tn_22k_rate" in update_data
        and abs(update_data["current_tn_22k_rate"] - prev_rate) >= 0.01
    ):
        rates = await fetch_market_rates()
        now_utc = datetime.now(timezone.utc)
        now_ist = now_utc.astimezone(IST)
        record_actual_publication_and_validate(
            db,
            db_settings=db_settings,
            publication_date=now_ist.strftime("%d/%b/%Y"),
            session=infer_session_from_ist(now_utc),
            actual_22k_rate=update_data["current_tn_22k_rate"],
            actual_24k_rate=update_data.get("current_tn_24k_rate"),
            source="manual_entry",
            publication_timestamp=None,
            publication_timestamp_verified=False,
            detection_timestamp=now_utc,
            fallback_xau_usd=rates.xau_usd,
            fallback_usd_inr=rates.usd_inr,
        )

    for field, value in update_data.items():
        setattr(db_settings, field, value)

    if cal_changed:
        db_settings.parameter_version = (db_settings.parameter_version or 1) + 1
        db.add(
            CalibrationHistory(
                version=db_settings.parameter_version,
                customs_duty_pct=db_settings.customs_duty_pct,
                local_premium_pct=db_settings.local_premium_pct,
                calibration_offset_inr=db_settings.calibration_offset_inr,
                reason="manual_calibration",
            )
        )

    db.commit()
    db.refresh(db_settings)
    return _settings_out(db_settings)


@app.post("/api/alert-targets", response_model=AlertTargetOut)
async def upsert_alert_target(
    payload: AlertTargetCreate,
    db: Session = Depends(get_db),
) -> AlertTargetOut:
    """
    Add a new price target, or update/replace if the same target_price already exists.
    Captures the latest valid predicted price as starting reference without triggering
    on historical movements before creation.
    """
    db_settings = _get_or_404_settings(db)
    db_settings.alerts_enabled = True

    rates = await fetch_market_rates()
    pred = calculate_prediction(
        xau_usd=rates.xau_usd,
        usd_inr=rates.usd_inr,
        current_tn_22k_rate=db_settings.current_tn_22k_rate,
        customs_duty_pct=db_settings.customs_duty_pct,
        local_premium_pct=db_settings.local_premium_pct,
        calibration_offset_inr=db_settings.calibration_offset_inr,
    )

    rounded_price = round(payload.target_price, 2)
    existing = (
        db.query(AlertTarget)
        .filter(AlertTarget.target_price == rounded_price)
        .first()
    )
    if existing:
        existing.alert_mode = payload.alert_mode
        existing.enabled = True
        existing.status = "Active"
        existing.last_seen_price = pred.expected_22k_1g
        existing.last_evaluated_at = datetime.now(timezone.utc)
        target = existing
    else:
        target = AlertTarget(
            target_price=rounded_price,
            alert_mode=payload.alert_mode,
            enabled=True,
            status="Active",
            trigger_count=0,
            last_seen_price=pred.expected_22k_1g,
            last_evaluated_at=datetime.now(timezone.utc),
        )
        db.add(target)

    db.commit()
    db.refresh(target)
    return AlertTargetOut.model_validate(target)


@app.patch("/api/alert-targets/{target_id}", response_model=AlertTargetOut)
async def update_alert_target(
    target_id: int,
    payload: AlertTargetUpdate,
    db: Session = Depends(get_db),
) -> AlertTargetOut:
    """Toggle enabled state or alert_mode on a saved target."""
    target = db.query(AlertTarget).filter(AlertTarget.id == target_id).first()
    if not target:
        raise HTTPException(status_code=404, detail="Alert target not found")

    data = payload.model_dump(exclude_unset=True)
    for field, value in data.items():
        setattr(target, field, value)

    if "enabled" in data:
        target.status = "Active" if data["enabled"] else "Paused"

    db.commit()
    db.refresh(target)
    return AlertTargetOut.model_validate(target)


@app.delete("/api/alert-targets/{target_id}")
async def delete_alert_target_by_id(
    target_id: int,
    db: Session = Depends(get_db),
) -> dict[str, int]:
    """Delete a specific target alert by ID."""
    target = db.query(AlertTarget).filter(AlertTarget.id == target_id).first()
    if not target:
        raise HTTPException(status_code=404, detail="Alert target not found")
    db.delete(target)
    db.commit()
    return {"deleted_id": target_id}


@app.delete("/api/alert-target", response_model=SettingsOut)
async def delete_alert_target(db: Session = Depends(get_db)) -> SettingsOut:
    """Disable scheduled alerts."""
    db_settings = _get_or_404_settings(db)
    db_settings.target_alert_22k = None
    db_settings.alerts_enabled = False
    db.commit()
    db.refresh(db_settings)
    return _settings_out(db_settings)


@app.delete("/api/alerts")
async def clear_alert_logs(db: Session = Depends(get_db)) -> dict[str, int]:
    """Clear all stored alert logs from SQLite/Postgres."""
    deleted = db.query(AlertLog).delete()
    db.commit()
    return {"deleted": deleted}


@app.post("/api/test-alert", response_model=TestAlertResponse)
async def trigger_test_alert(db: Session = Depends(get_db)) -> TestAlertResponse:
    """Trigger a test notification to verify alert delivery and log it."""
    db_settings = _get_or_404_settings(db)
    rates = await fetch_market_rates()

    pred = calculate_prediction(
        xau_usd=rates.xau_usd,
        usd_inr=rates.usd_inr,
        current_tn_22k_rate=db_settings.current_tn_22k_rate,
        customs_duty_pct=db_settings.customs_duty_pct,
        local_premium_pct=db_settings.local_premium_pct,
        calibration_offset_inr=db_settings.calibration_offset_inr,
    )

    msg = (
        f"<b>TN Gold Pulse — Test Alert</b>\n"
        f"Expected 22K (1g): <b>₹{pred.expected_22k_1g:,.2f}</b>\n"
        f"Current TN 22K: ₹{db_settings.current_tn_22k_rate:,.2f}\n"
        f"Signal: {pred.signal}\n"
        f"View Dashboard:\n{app_config.dashboard_url}"
    )

    result = await send_telegram_alert(msg)

    alert_entry = AlertLog(
        alert_type="test",
        expected_22k_1g=pred.expected_22k_1g,
        target_alert_22k=0.0,
        message=msg,
        delivered=result.delivered,
        delivery_status=result.delivery_status,
        retry_count=result.retry_count,
        delivery_detail=result.detail,
    )
    db.add(alert_entry)
    db.commit()
    db.refresh(alert_entry)

    return TestAlertResponse(
        success=result.delivered,
        simulated=result.simulated,
        detail=result.detail,
        alert=alert_entry,
    )


@app.get("/api/predictions/chart")
async def get_prediction_chart(
    range_key: str = Query(default="24h", alias="range"),
    start: str | None = None,
    end: str | None = None,
    db: Session = Depends(get_db),
) -> dict:
    """
    Return historical prediction points, actual Chennai publications,
    alert trigger markers, reference snapshot markers, configured target lines,
    and 24h summary metrics for the interactive movement chart.
    """
    now_utc = datetime.now(timezone.utc)
    range_deltas = {
        "1h": timedelta(hours=1),
        "6h": timedelta(hours=6),
        "12h": timedelta(hours=12),
        "24h": timedelta(hours=24),
        "7d": timedelta(days=7),
    }

    if range_key == "custom" and start and end:
        start_dt = datetime.fromisoformat(start.replace("Z", "+00:00"))
        end_dt = datetime.fromisoformat(end.replace("Z", "+00:00"))
        if start_dt.tzinfo is None:
            start_dt = start_dt.replace(tzinfo=timezone.utc)
        if end_dt.tzinfo is None:
            end_dt = end_dt.replace(tzinfo=timezone.utc)
    else:
        delta = range_deltas.get(range_key, timedelta(hours=24))
        start_dt = now_utc - delta
        end_dt = now_utc

    predictions = (
        db.query(RateHistory)
        .filter(RateHistory.created_at >= start_dt, RateHistory.created_at <= end_dt)
        .order_by(RateHistory.created_at.asc())
        .all()
    )
    publications = (
        db.query(ActualRatePublication)
        .filter(
            ActualRatePublication.detection_timestamp >= start_dt,
            ActualRatePublication.detection_timestamp <= end_dt,
        )
        .order_by(ActualRatePublication.detection_timestamp.asc())
        .all()
    )
    alert_events = (
        db.query(AlertTriggerEvent)
        .filter(
            AlertTriggerEvent.triggered_at >= start_dt,
            AlertTriggerEvent.triggered_at <= end_dt,
        )
        .order_by(AlertTriggerEvent.triggered_at.asc())
        .all()
    )
    references = (
        db.query(ReferenceSnapshot)
        .filter(
            ReferenceSnapshot.collection_timestamp >= start_dt,
            ReferenceSnapshot.collection_timestamp <= end_dt,
        )
        .order_by(ReferenceSnapshot.collection_timestamp.asc())
        .all()
    )
    targets = db.query(AlertTarget).order_by(AlertTarget.target_price.desc()).all()
    db_settings = _get_or_404_settings(db)

    # 24-hour summary metrics from genuine DB records
    cutoff_24h = now_utc - timedelta(hours=24)
    preds_24h = (
        db.query(RateHistory)
        .filter(RateHistory.created_at >= cutoff_24h)
        .order_by(RateHistory.created_at.asc())
        .all()
    )
    if preds_24h:
        prices_24h = [p.expected_22k_1g for p in preds_24h]
        latest_pred = preds_24h[-1].expected_22k_1g
        high_24h = max(prices_24h)
        low_24h = min(prices_24h)
        movement_24h = round(latest_pred - preds_24h[0].expected_22k_1g, 2)
        last_updated = preds_24h[-1].created_at
    else:
        latest_pred = None
        high_24h = None
        low_24h = None
        movement_24h = None
        last_updated = None

    return {
        "range": range_key,
        "window_start": _iso_utc(start_dt),
        "window_end": _iso_utc(end_dt),
        "predictions": [
            {
                "id": p.id,
                "timestamp": _iso_utc(p.created_at),
                "expected_22k_1g": p.expected_22k_1g,
                "expected_24k_1g": p.expected_24k_1g,
                "baseline_predicted_22k": p.baseline_predicted_22k,
                "actual_22k_1g": p.current_tn_22k_rate,
                "xau_usd": p.xau_usd,
                "usd_inr": p.usd_inr,
                "signal": p.signal,
                "source": p.source,
                "freshness": p.data_freshness_status,
            }
            for p in predictions
        ],
        "publications": [
            {
                "id": pub.id,
                "timestamp": _iso_utc(pub.publication_timestamp or pub.detection_timestamp),
                "detection_timestamp": _iso_utc(pub.detection_timestamp),
                "publication_date": pub.publication_date,
                "session": pub.session,
                "actual_22k_rate": pub.actual_22k_rate,
                "actual_24k_rate": pub.actual_24k_rate,
                "source": pub.source,
                "timestamp_verified": pub.publication_timestamp_verified,
            }
            for pub in publications
        ],
        "alert_events": [
            {
                "id": ev.id,
                "timestamp": _iso_utc(ev.triggered_at),
                "target_price": ev.target_price,
                "current_price": ev.current_price,
                "direction": ev.direction,
                "alert_mode": ev.alert_mode,
            }
            for ev in alert_events
        ],
        "references": [
            {
                "id": r.id,
                "timestamp": _iso_utc(r.publication_timestamp or r.collection_timestamp),
                "actual_22k_rate": r.actual_22k_rate,
                "xau_usd": r.xau_usd,
                "usd_inr": r.usd_inr,
                "session": r.session,
            }
            for r in references
        ],
        "targets": [
            {
                "id": t.id,
                "target_price": t.target_price,
                "alert_mode": t.alert_mode,
                "enabled": t.enabled,
                "status": t.status,
            }
            for t in targets
        ],
        "summary": {
            "latest_predicted": latest_pred,
            "current_actual": db_settings.current_tn_22k_rate,
            "high_24h": high_24h,
            "low_24h": low_24h,
            "movement_24h": movement_24h,
            "diff_inr": (
                round(latest_pred - db_settings.current_tn_22k_rate, 2)
                if latest_pred is not None
                else None
            ),
            "last_updated": _iso_utc(last_updated),
        },
    }


@app.get("/api/accuracy")
async def get_accuracy_dashboard(db: Session = Depends(get_db)) -> dict:
    """Return session-level & lead-time accuracy metrics, validated sessions, and calibration history."""
    validations = (
        db.query(PredictionValidation)
        .order_by(PredictionValidation.actual_published_at.desc())
        .all()
    )
    publications = (
        db.query(ActualRatePublication)
        .order_by(ActualRatePublication.detection_timestamp.desc())
        .limit(50)
        .all()
    )
    cal_history = (
        db.query(CalibrationHistory)
        .order_by(CalibrationHistory.effective_from.desc())
        .limit(20)
        .all()
    )

    summary = compute_accuracy_summary(validations)

    val_by_pub: dict[int, dict[str, ValidationOut]] = {}
    for v in validations:
        val_by_pub.setdefault(v.publication_id, {})[v.checkpoint] = (
            ValidationOut.model_validate(v)
        )

    sessions = []
    for pub in publications:
        cps = val_by_pub.get(pub.id, {})
        sessions.append(
            {
                "publication": ActualPublicationOut.model_validate(pub),
                "primary_validation": cps.get("last_before_pub"),
                "checkpoints": cps,
            }
        )

    return {
        "summary": summary,
        "sessions": sessions,
        "calibration_history": [
            CalibrationHistoryOut.model_validate(c) for c in cal_history
        ],
    }


@app.get("/api/accuracy/session/{publication_id}")
async def get_accuracy_session_detail(
    publication_id: int,
    db: Session = Depends(get_db),
) -> dict:
    """Return 24-hour pre-publication prediction movement and checkpoints for a session."""
    pub = (
        db.query(ActualRatePublication)
        .filter(ActualRatePublication.id == publication_id)
        .first()
    )
    if not pub:
        raise HTTPException(status_code=404, detail="Publication not found")

    effective_time = pub.publication_timestamp or pub.detection_timestamp
    if effective_time.tzinfo is None:
        effective_time = effective_time.replace(tzinfo=timezone.utc)
    start_24h = effective_time - timedelta(hours=24)

    movement = (
        db.query(RateHistory)
        .filter(
            RateHistory.created_at >= start_24h,
            RateHistory.created_at <= effective_time,
        )
        .order_by(RateHistory.created_at.asc())
        .all()
    )
    checkpoints = (
        db.query(PredictionValidation)
        .filter(PredictionValidation.publication_id == publication_id)
        .all()
    )

    return {
        "publication": ActualPublicationOut.model_validate(pub),
        "checkpoints": [ValidationOut.model_validate(c) for c in checkpoints],
        "pre_publication_movement": [
            {
                "id": p.id,
                "timestamp": _iso_utc(p.created_at),
                "expected_22k_1g": p.expected_22k_1g,
                "baseline_predicted_22k": p.baseline_predicted_22k,
                "xau_usd": p.xau_usd,
                "usd_inr": p.usd_inr,
                "signal": p.signal,
            }
            for p in movement
        ],
    }
