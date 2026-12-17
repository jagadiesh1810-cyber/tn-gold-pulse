"""APScheduler background job for continuous prediction history, validation, and alerts."""

import asyncio
import logging
from datetime import datetime, timedelta, timezone

from apscheduler.schedulers.asyncio import AsyncIOScheduler
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from config import get_settings
from database import SessionLocal
from engine import (
    PURITY_22K_FACTOR,
    TROY_OUNCE_TO_GRAMS,
    PredictionResult,
    calculate_prediction,
    calculate_reference_baseline,
    evaluate_decimal_crossing,
)
from fetcher import (
    MarketRates,
    assess_market_freshness,
    fetch_chennai_gold_rate,
    fetch_historical_spot_near,
    fetch_market_rates,
    infer_session_from_ist,
)
from models import (
    AlertLog,
    AlertTarget,
    AlertTriggerEvent,
    AppSettings,
    CalibrationHistory,
    RateHistory,
    ReferenceSnapshot,
)
from notifier import (
    format_target_alert_message,
    format_validation_report_message,
    send_telegram_alert,
)
from validation import record_actual_publication_and_validate

logger = logging.getLogger(__name__)

scheduler = AsyncIOScheduler()
_eval_lock = asyncio.Lock()


def record_prediction_snapshot(
    db: Session,
    db_settings: AppSettings,
    rates: MarketRates,
    pred: PredictionResult,
    freshness_status: str,
    target_date: str = "",
    target_session: str = "morning",
) -> RateHistory:
    """Persist an immutable RateHistory prediction snapshot on every valid market refresh."""
    app_config = get_settings()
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

    snapshot = RateHistory(
        xau_usd=rates.xau_usd,
        usd_inr=rates.usd_inr,
        expected_24k_1g=pred.expected_24k_1g,
        expected_22k_1g=pred.expected_22k_1g,
        current_tn_22k_rate=db_settings.current_tn_22k_rate,
        diff_inr=pred.diff_inr,
        signal=pred.signal,
        source=rates.source,
        target_date=target_date,
        target_session=target_session,
        predicted_sovereign_8g=pred.predicted_sovereign_8g,
        current_tn_24k_rate=db_settings.current_tn_24k_rate,
        base_24k_1g=pred.base_24k_1g,
        customs_duty_pct=db_settings.customs_duty_pct,
        local_premium_pct=db_settings.local_premium_pct,
        calibration_offset_inr=db_settings.calibration_offset_inr,
        baseline_predicted_22k=baseline_22k,
        reference_snapshot_id=db_settings.active_reference_id,
        model_version=app_config.model_version,
        market_data_timestamp=rates.fetched_at,
        data_freshness_status=freshness_status,
    )
    db.add(snapshot)
    db.flush()
    return snapshot


async def sync_chennai_board_if_needed(
    db: Session,
    db_settings: AppSettings,
    rates: MarketRates,
    force_refresh: bool = False,
) -> bool:
    """
    Sync today's official Chennai MJDMA morning/evening/intraday board rate.
    Preserves prior predictions, validates them against the new actual rate,
    creates a new ReferenceSnapshot, and sends an optional Telegram validation report.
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

    now_utc = datetime.now(timezone.utc)
    session_name = infer_session_from_ist(board.publication_timestamp or now_utc)

    # Use market spot at the actual publication timestamp (so Local & Cloud match!)
    anchor_xau = rates.xau_usd
    anchor_inr = rates.usd_inr
    if board.publication_timestamp is not None:
        prior_hist = (
            db.query(RateHistory)
            .filter(
                RateHistory.created_at <= board.publication_timestamp,
                RateHistory.xau_usd > 0,
                RateHistory.usd_inr > 0,
            )
            .order_by(RateHistory.created_at.desc())
            .first()
        )
        if prior_hist is not None:
            anchor_xau = prior_hist.xau_usd
            anchor_inr = prior_hist.usd_inr
        else:
            hist_xau, hist_inr = await fetch_historical_spot_near(board.publication_timestamp)
            if hist_xau is not None:
                anchor_xau = hist_xau
            if hist_inr is not None:
                anchor_inr = hist_inr

    pub_result = record_actual_publication_and_validate(
        db,
        db_settings=db_settings,
        publication_date=board.date_label,
        session=session_name,
        actual_22k_rate=board.rate_22k_1g,
        actual_24k_rate=board.rate_24k_1g,
        source="livechennai",
        publication_timestamp=board.publication_timestamp,
        publication_timestamp_verified=board.publication_timestamp_verified,
        detection_timestamp=now_utc,
        fallback_xau_usd=anchor_xau,
        fallback_usd_inr=anchor_inr,
    )

    # Update current settings & re-anchor calibration offset ONLY for future predictions
    base_24k_1g = (anchor_xau / TROY_OUNCE_TO_GRAMS) * anchor_inr
    landed_24k = (
        base_24k_1g
        * (1.0 + db_settings.customs_duty_pct / 100.0)
        * (1.0 + db_settings.local_premium_pct / 100.0)
    )
    target_24k = board.rate_24k_1g or (board.rate_22k_1g / PURITY_22K_FACTOR)
    new_offset = round(target_24k - landed_24k, 2)

    db_settings.current_tn_22k_rate = board.rate_22k_1g
    db_settings.current_tn_24k_rate = board.rate_24k_1g
    db_settings.chennai_last_updated = board.last_updated

    if abs(new_offset - db_settings.calibration_offset_inr) >= 0.01:
        db_settings.calibration_offset_inr = new_offset
        db_settings.parameter_version = (db_settings.parameter_version or 1) + 1
        db.add(
            CalibrationHistory(
                version=db_settings.parameter_version,
                customs_duty_pct=db_settings.customs_duty_pct,
                local_premium_pct=db_settings.local_premium_pct,
                calibration_offset_inr=new_offset,
                reason=f"auto_anchor:{board.date_label}:{session_name}",
            )
        )

    # Send optional Telegram validation report (max once per verified rate publication)
    if pub_result is not None:
        pub, last_val = pub_result
        if (
            db_settings.validation_reports_enabled
            and not pub.validation_report_sent
            and last_val is not None
        ):
            app_config = get_settings()
            report_msg = format_validation_report_message(
                session=pub.session,
                previous_actual_rate=last_val.previous_actual_rate,
                last_prediction=last_val.predicted_rate,
                actual_published_rate=last_val.actual_rate,
                predicted_movement=last_val.predicted_rate - last_val.previous_actual_rate,
                actual_movement=last_val.actual_rate - last_val.previous_actual_rate,
                absolute_error=last_val.absolute_error,
                percentage_error=last_val.percentage_error,
                directional_correct=last_val.directional_correct,
                lead_time_minutes=last_val.lead_time_minutes,
                prediction_generated_at=last_val.prediction_generated_at,
                actual_published_at=last_val.actual_published_at,
                dashboard_url=app_config.dashboard_url,
            )
            res = await send_telegram_alert(report_msg)
            pub.validation_report_sent = True
            db.add(
                AlertLog(
                    alert_type="validation_report",
                    expected_22k_1g=last_val.predicted_rate,
                    target_alert_22k=last_val.actual_rate,
                    message=report_msg,
                    delivered=res.delivered,
                    delivery_status=res.delivery_status,
                    retry_count=res.retry_count,
                    delivery_detail=res.detail,
                )
            )

    logger.info(
        "Synced Chennai MJDMA board (%s): 22K=₹%.2f, 24K=₹%.2f, anchor offset=₹%.2f",
        board.last_updated,
        board.rate_22k_1g,
        board.rate_24k_1g,
        db_settings.calibration_offset_inr,
    )
    return True


async def evaluate_alert_target(
    db: Session,
    target: AlertTarget,
    db_settings: AppSettings,
    pred: PredictionResult,
    *,
    is_fresh: bool = True,
    freshness_status: str = "fresh",
) -> AlertTriggerEvent | None:
    """
    Evaluate a single AlertTarget using exact Decimal bidirectional crossing detection.
    - Requires valid, fresh live market data (no simulated/stale alerts).
    - Initializes reference price without triggering on pre-creation movements.
    - Prevents duplicate events via idempotency_key.
    """
    if not db_settings.alerts_enabled or not target.enabled:
        return None
    if not is_fresh:
        logger.debug(
            "Skipping alert evaluation for target ₹%.2f (data_freshness=%s)",
            target.target_price,
            freshness_status,
        )
        return None

    now_utc = datetime.now(timezone.utc)
    curr = pred.expected_22k_1g
    prev = target.last_seen_price
    target.last_evaluated_at = now_utc

    if prev is None:
        # Capture starting reference without triggering on historical movement
        target.last_seen_price = curr
        return None

    crossing = evaluate_decimal_crossing(prev, curr, target.target_price)
    target.last_seen_price = curr

    if not crossing.should_trigger:
        return None

    next_status = "Completed" if target.alert_mode == "one_time" else "Active"
    created_ts = int(target.created_at.timestamp()) if target.created_at else 0
    idem_key = (
        f"{target.id}:{created_ts}:{target.trigger_count + 1}:"
        f"{crossing.direction}:{prev:.2f}:{curr:.2f}"
    )

    event = AlertTriggerEvent(
        target_id=target.id,
        target_price=target.target_price,
        previous_price=prev,
        current_price=curr,
        movement=crossing.movement,
        direction=crossing.direction,
        alert_mode=target.alert_mode,
        alert_status=next_status,
        actual_22k_rate=db_settings.current_tn_22k_rate,
        signal=pred.signal,
        freshness_status=freshness_status,
        idempotency_key=idem_key,
        delivery_status="pending",
        retry_count=0,
        triggered_at=now_utc,
    )
    try:
        with db.begin_nested():
            db.add(event)
            db.flush()
    except IntegrityError:
        logger.warning("Duplicate alert event prevented: %s", idem_key)
        return None

    app_config = get_settings()
    msg = format_target_alert_message(
        target_price=target.target_price,
        previous_price=prev,
        current_price=curr,
        movement=crossing.movement,
        direction=crossing.direction,
        actual_chennai_22k=db_settings.current_tn_22k_rate,
        signal=pred.signal,
        alert_mode=target.alert_mode,
        alert_status=next_status,
        triggered_at=now_utc,
        freshness_status=freshness_status,
        dashboard_url=app_config.dashboard_url,
    )
    result = await send_telegram_alert(msg)

    event.delivery_status = result.delivery_status
    event.retry_count = result.retry_count
    event.delivery_detail = result.detail

    db.add(
        AlertLog(
            alert_type="scheduled",
            expected_22k_1g=curr,
            target_alert_22k=target.target_price,
            message=msg,
            delivered=result.delivered,
            delivery_status=result.delivery_status,
            retry_count=result.retry_count,
            delivery_detail=result.detail,
        )
    )

    target.trigger_count = (target.trigger_count or 0) + 1
    target.last_triggered_at = now_utc
    if target.alert_mode == "one_time":
        target.enabled = False
        target.status = "Completed"
    else:
        target.status = "Active"

    return event


async def poll_and_evaluate_rates() -> None:
    """Fetch rates, persist continuous prediction snapshot, and evaluate active targets."""
    async with _eval_lock:
        app_config = get_settings()
        rates = await fetch_market_rates(force_refresh=True)
        is_fresh, freshness_status = assess_market_freshness(
            rates, stale_seconds=app_config.stale_data_seconds
        )

        with SessionLocal() as db:
            db_settings = db.query(AppSettings).filter(AppSettings.id == 1).first()
            if not db_settings:
                return

            await sync_chennai_board_if_needed(db, db_settings, rates)

            pred = calculate_prediction(
                xau_usd=rates.xau_usd,
                usd_inr=rates.usd_inr,
                current_tn_22k_rate=db_settings.current_tn_22k_rate,
                customs_duty_pct=db_settings.customs_duty_pct,
                local_premium_pct=db_settings.local_premium_pct,
                calibration_offset_inr=db_settings.calibration_offset_inr,
            )

            # Save continuous prediction snapshot on every valid market refresh
            if rates.xau_usd > 0 and rates.usd_inr > 0:
                target_session = infer_session_from_ist(datetime.now(timezone.utc))
                target_date = datetime.now(timezone.utc).strftime("%d/%b/%Y")
                record_prediction_snapshot(
                    db,
                    db_settings,
                    rates,
                    pred,
                    freshness_status=freshness_status,
                    target_date=target_date,
                    target_session=target_session,
                )

                # Rolling 30-day (1-month) retention for RateHistory
                retention_cutoff = datetime.now(timezone.utc) - timedelta(
                    days=app_config.history_retention_days
                )
                db.query(RateHistory).filter(
                    RateHistory.created_at < retention_cutoff
                ).delete(synchronize_session=False)

            if db_settings.alerts_enabled and is_fresh:
                targets = (
                    db.query(AlertTarget).filter(AlertTarget.enabled.is_(True)).all()
                )
                for target in targets:
                    await evaluate_alert_target(
                        db,
                        target,
                        db_settings,
                        pred,
                        is_fresh=is_fresh,
                        freshness_status=freshness_status,
                    )

            db.commit()
            logger.info(
                "Polled rates (%s/%s): XAU=%.2f, INR=%.2f, Expected 22K=₹%.2f (%s)",
                rates.source,
                freshness_status,
                rates.xau_usd,
                rates.usd_inr,
                pred.expected_22k_1g,
                pred.signal_code,
            )


def start_scheduler() -> None:
    """Register the polling job and start APScheduler."""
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
