"""FastAPI entrypoint for TN Gold Pulse."""

from datetime import datetime, timedelta, timezone
import logging
from contextlib import asynccontextmanager

from fastapi import Depends, FastAPI, HTTPException
from fastapi.middleware.cors import CORSMiddleware
from sqlalchemy.orm import Session

from config import get_settings
from database import get_db, init_db
from engine import calculate_prediction
from fetcher import fetch_chennai_gold_rate, fetch_market_rates
from models import AlertLog, AlertTarget, AppSettings, RateHistory
from notifier import send_telegram_alert
from scheduler import (
    evaluate_alert_target,
    poll_and_evaluate_rates,
    start_scheduler,
    stop_scheduler,
    sync_chennai_board_if_needed,
)
from schemas import (
    AlertTargetCreate,
    AlertTargetOut,
    AlertTargetUpdate,
    DashboardResponse,
    PredictionBreakdown,
    SettingsOut,
    SettingsUpdate,
    TestAlertResponse,
)

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s [%(levelname)s] %(name)s: %(message)s",
)

app_config = get_settings()


@asynccontextmanager
async def lifespan(_app: FastAPI):
    """Initialize SQLite tables, run initial poll, and manage scheduler lifecycle."""
    init_db()
    await poll_and_evaluate_rates()
    start_scheduler()
    try:
        yield
    finally:
        stop_scheduler()


app = FastAPI(
    title="TN Gold Pulse API",
    description="Tamil Nadu (Chennai MJDMA) 22K & 24K Gold Rate Prediction API",
    version="1.0.0",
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


@app.get("/api/dashboard", response_model=DashboardResponse)
async def get_dashboard(
    force: bool = False,
    db: Session = Depends(get_db),
) -> DashboardResponse:
    """Return live/fallback rates, 22K/24K predictions, Buy/Wait signal, and alert logs."""
    db_settings = _get_or_404_settings(db)
    rates = await fetch_market_rates(force_refresh=force)
    if await sync_chennai_board_if_needed(db_settings, rates, force_refresh=force):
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
            current_tn_22k_rate=db_settings.current_tn_22k_rate,
            diff_inr=pred.diff_inr,
            signal=pred.signal,
            signal_code=pred.signal_code,
            data_source=rates.source,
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
    """Update calibration, tax percentages, current TN 22K rate, and alert targets."""
    db_settings = _get_or_404_settings(db)

    update_data = payload.model_dump(exclude_unset=True)
    for field, value in update_data.items():
        setattr(db_settings, field, value)

    db.commit()
    db.refresh(db_settings)
    return _settings_out(db_settings)


@app.post("/api/alert-targets", response_model=AlertTargetOut)
async def upsert_alert_target(
    payload: AlertTargetCreate,
    db: Session = Depends(get_db),
) -> AlertTargetOut:
    """Add a new price target, or update/replace if the same target_price already exists."""
    db_settings = _get_or_404_settings(db)
    db_settings.alerts_enabled = True

    rounded_price = round(payload.target_price, 2)
    existing = (
        db.query(AlertTarget)
        .filter(AlertTarget.target_price == rounded_price)
        .first()
    )
    if existing:
        existing.alert_mode = payload.alert_mode
        existing.enabled = True
        existing.last_triggered_at = None
        target = existing
    else:
        target = AlertTarget(
            target_price=rounded_price,
            alert_mode=payload.alert_mode,
            enabled=True,
        )
        db.add(target)

    db.commit()
    db.refresh(target)

    # Anchor last_seen_price to current expected rate; fires immediately only on exact hit
    rates = await fetch_market_rates()
    pred = calculate_prediction(
        xau_usd=rates.xau_usd,
        usd_inr=rates.usd_inr,
        current_tn_22k_rate=db_settings.current_tn_22k_rate,
        customs_duty_pct=db_settings.customs_duty_pct,
        local_premium_pct=db_settings.local_premium_pct,
        calibration_offset_inr=db_settings.calibration_offset_inr,
    )
    target.last_seen_price = None
    await evaluate_alert_target(db, target, db_settings, pred)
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

    for field, value in payload.model_dump(exclude_unset=True).items():
        setattr(target, field, value)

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
    """Delete the active target alert and disable scheduled alerts."""
    db_settings = _get_or_404_settings(db)
    db_settings.target_alert_22k = None
    db_settings.alerts_enabled = False
    db.commit()
    db.refresh(db_settings)
    return _settings_out(db_settings)


@app.delete("/api/alerts")
async def clear_alert_logs(db: Session = Depends(get_db)) -> dict[str, int]:
    """Clear all stored alert logs from SQLite."""
    deleted = db.query(AlertLog).delete()
    db.commit()
    return {"deleted": deleted}


@app.post("/api/test-alert", response_model=TestAlertResponse)
async def trigger_test_alert(db: Session = Depends(get_db)) -> TestAlertResponse:
    """Trigger a test notification to verify alert delivery and log it in SQLite."""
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

    target_val = db_settings.target_alert_22k or 0.0
    msg = (
        f"<b>TN Gold Pulse — Test Alert</b>\n"
        f"Expected 22K (1g): <b>₹{pred.expected_22k_1g:,.2f}</b>\n"
        f"Current TN 22K: ₹{db_settings.current_tn_22k_rate:,.2f}\n"
        f"Target Alert: {'₹{:,.2f}'.format(target_val) if db_settings.target_alert_22k else 'Not set'}\n"
        f"Signal: {pred.signal}"
    )

    result = await send_telegram_alert(msg)

    alert_entry = AlertLog(
        alert_type="test",
        expected_22k_1g=pred.expected_22k_1g,
        target_alert_22k=target_val,
        message=msg,
        delivered=result.delivered,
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
