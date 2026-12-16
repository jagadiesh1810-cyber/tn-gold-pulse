"""APScheduler background job for 15-minute rate polling and target alerts."""

import logging
from datetime import datetime, timedelta, timezone

from apscheduler.schedulers.asyncio import AsyncIOScheduler

from config import get_settings
from database import SessionLocal
from engine import PURITY_22K_FACTOR, TROY_OUNCE_TO_GRAMS, PredictionResult, calculate_prediction
from fetcher import MarketRates, fetch_chennai_gold_rate, fetch_market_rates
from models import AlertLog, AlertTarget, AppSettings, RateHistory
from notifier import send_telegram_alert

logger = logging.getLogger(__name__)

scheduler = AsyncIOScheduler()


async def sync_chennai_board_if_needed(
    db_settings: AppSettings,
    rates: MarketRates,
    force_refresh: bool = False,
) -> bool:
    """
    Sync today's official Chennai MJDMA morning/evening board rate if auto-sync is enabled.
    When a new MJDMA fix is detected, re-anchor calibration_offset_inr against live spot
    so subsequent intraday/overnight XAU/USD & USD/INR moves predict tomorrow's change.
    """
    if not db_settings.auto_sync_chennai_rate:
        return False

    board = await fetch_chennai_gold_rate(force_refresh=force_refresh)
    if not board:
        return False

    if (
        board.last_updated == db_settings.chennai_last_updated
        and board.rate_22k_1g == db_settings.current_tn_22k_rate
    ):
        return False

    base_24k_1g = (rates.xau_usd / TROY_OUNCE_TO_GRAMS) * rates.usd_inr
    landed_24k = (
        base_24k_1g
        * (1.0 + db_settings.customs_duty_pct / 100.0)
        * (1.0 + db_settings.local_premium_pct / 100.0)
    )
    # Anchor 24K offset to today's official Chennai 24K/22K fix
    target_24k = board.rate_24k_1g or (board.rate_22k_1g / PURITY_22K_FACTOR)
    db_settings.current_tn_22k_rate = board.rate_22k_1g
    db_settings.current_tn_24k_rate = board.rate_24k_1g
    db_settings.chennai_last_updated = board.last_updated
    db_settings.calibration_offset_inr = round(target_24k - landed_24k, 2)
    logger.info(
        "Synced Chennai MJDMA board (%s): 22K=₹%.2f, 24K=₹%.2f, anchor offset=₹%.2f",
        board.last_updated,
        board.rate_22k_1g,
        board.rate_24k_1g,
        db_settings.calibration_offset_inr,
    )
    return True


async def evaluate_alert_target(
    db,
    target: AlertTarget,
    db_settings: AppSettings,
    pred: PredictionResult,
) -> None:
    """
    Evaluate a single AlertTarget using bidirectional crossing detection (no cooldown).
    Alerts only when expected_22k_1g crosses target_price (either dropping or rising).
    """
    if not db_settings.alerts_enabled or not target.enabled:
        return

    curr = pred.expected_22k_1g
    prev = target.last_seen_price
    t_price = target.target_price

    if prev is None:
        target.last_seen_price = curr
        if abs(curr - t_price) < 0.5:
            direction = "Hit exact target"
        else:
            return
    else:
        crossed_down = prev > t_price and curr <= t_price
        crossed_up = prev < t_price and curr >= t_price
        target.last_seen_price = curr

        if crossed_down:
            direction = "Dropped to/below"
        elif crossed_up:
            direction = "Rose to/above"
        else:
            return

    mode_label = "One-Time" if target.alert_mode == "one_time" else "Every Hit"
    msg = (
        f"<b>TN Gold Pulse Alert ({direction})</b>\n"
        f"Expected 22K (1g): <b>₹{curr:,.2f}</b>\n"
        f"Target Hit: ₹{t_price:,.2f} ({mode_label})\n"
        f"Current TN 22K: ₹{db_settings.current_tn_22k_rate:,.2f}\n"
        f"Signal: {pred.signal}"
    )
    result = await send_telegram_alert(msg)
    db.add(
        AlertLog(
            alert_type="scheduled",
            expected_22k_1g=curr,
            target_alert_22k=t_price,
            message=msg,
            delivered=result.delivered,
            delivery_detail=result.detail,
        )
    )
    target.last_triggered_at = datetime.now(timezone.utc)
    if target.alert_mode == "one_time":
        target.enabled = False


async def poll_and_evaluate_rates() -> None:
    """Fetch rates, persist a history snapshot, and evaluate all active target alerts."""
    app_config = get_settings()
    rates = await fetch_market_rates(force_refresh=True)

    with SessionLocal() as db:
        db_settings = db.query(AppSettings).filter(AppSettings.id == 1).first()
        if not db_settings:
            return

        await sync_chennai_board_if_needed(db_settings, rates)

        pred = calculate_prediction(
            xau_usd=rates.xau_usd,
            usd_inr=rates.usd_inr,
            current_tn_22k_rate=db_settings.current_tn_22k_rate,
            customs_duty_pct=db_settings.customs_duty_pct,
            local_premium_pct=db_settings.local_premium_pct,
            calibration_offset_inr=db_settings.calibration_offset_inr,
        )

        snapshot = RateHistory(
            xau_usd=rates.xau_usd,
            usd_inr=rates.usd_inr,
            expected_24k_1g=pred.expected_24k_1g,
            expected_22k_1g=pred.expected_22k_1g,
            current_tn_22k_rate=db_settings.current_tn_22k_rate,
            diff_inr=pred.diff_inr,
            signal=pred.signal,
            source=rates.source,
        )
        db.add(snapshot)

        if db_settings.alerts_enabled:
            targets = db.query(AlertTarget).filter(AlertTarget.enabled.is_(True)).all()
            for target in targets:
                await evaluate_alert_target(
                    db,
                    target,
                    db_settings,
                    pred,
                )

        db.commit()
        logger.info(
            "Polled rates (%s): XAU=%.2f, INR=%.2f, Expected 22K=₹%.2f (%s)",
            rates.source,
            rates.xau_usd,
            rates.usd_inr,
            pred.expected_22k_1g,
            pred.signal_code,
        )


def start_scheduler() -> None:
    """Register the 15-minute polling job and start APScheduler."""
    app_config = get_settings()
    if not scheduler.running:
        scheduler.add_job(
            poll_and_evaluate_rates,
            trigger="interval",
            minutes=app_config.poll_interval_minutes,
            id="poll_gold_rates",
            replace_existing=True,
        )
        scheduler.start()
        logger.info(
            "Scheduler started (interval=%d min)", app_config.poll_interval_minutes
        )


def stop_scheduler() -> None:
    """Shutdown APScheduler gracefully."""
    if scheduler.running:
        scheduler.shutdown(wait=False)
