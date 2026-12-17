"""Actual Chennai rate publication tracking, reference snapshots, and validation."""

import logging
import math
from datetime import datetime, timedelta, timezone
from zoneinfo import ZoneInfo

from sqlalchemy.orm import Session

from models import (
    ActualRatePublication,
    AppSettings,
    PredictionValidation,
    RateHistory,
    ReferenceSnapshot,
)

logger = logging.getLogger(__name__)
IST = ZoneInfo("Asia/Kolkata")

CHECKPOINT_OFFSETS: dict[str, timedelta | None] = {
    "last_before_pub": timedelta(0),
    "15m_before": timedelta(minutes=15),
    "30m_before": timedelta(minutes=30),
    "1h_before": timedelta(hours=1),
    "2h_before": timedelta(hours=2),
}


def _ensure_utc(dt: datetime | None) -> datetime:
    if dt is None:
        return datetime.now(timezone.utc)
    if dt.tzinfo is None:
        return dt.replace(tzinfo=timezone.utc)
    return dt.astimezone(timezone.utc)


def _direction_label(rate: float, previous_rate: float, flat_tol: float = 1.0) -> str:
    diff = rate - previous_rate
    if diff > flat_tol:
        return "UP"
    if diff < -flat_tol:
        return "DOWN"
    return "FLAT"


def create_reference_snapshot(
    db: Session,
    *,
    actual_22k_rate: float,
    actual_24k_rate: float | None,
    publication_date: str,
    publication_timestamp: datetime | None,
    collection_timestamp: datetime,
    session: str,
    fallback_xau_usd: float,
    fallback_usd_inr: float,
    customs_duty_pct: float,
    local_premium_pct: float,
    calibration_offset_inr: float,
    actual_rate_source: str,
) -> ReferenceSnapshot:
    """
    Create an immutable ReferenceSnapshot using market data available at or before
    the reference timestamp (never using future market data).
    """
    ref_time = _ensure_utc(publication_timestamp or collection_timestamp)

    # Find latest valid RateHistory snapshot at or before ref_time (no future leakage)
    prior_market = (
        db.query(RateHistory)
        .filter(
            RateHistory.created_at <= ref_time,
            RateHistory.xau_usd > 0,
            RateHistory.usd_inr > 0,
        )
        .order_by(RateHistory.created_at.desc())
        .first()
    )

    if prior_market is not None:
        ref_xau = prior_market.xau_usd
        ref_inr = prior_market.usd_inr
        ref_mcx = prior_market.mcx_gold_inr
        market_ts = _ensure_utc(prior_market.market_data_timestamp or prior_market.created_at)
        diff_seconds = max(0, int((ref_time - market_ts).total_seconds()))
    else:
        ref_xau = fallback_xau_usd
        ref_inr = fallback_usd_inr
        ref_mcx = None
        diff_seconds = 0

    snapshot = ReferenceSnapshot(
        actual_22k_rate=actual_22k_rate,
        actual_24k_rate=actual_24k_rate,
        publication_date=publication_date,
        publication_timestamp=_ensure_utc(publication_timestamp) if publication_timestamp else None,
        collection_timestamp=_ensure_utc(collection_timestamp),
        session=session,
        xau_usd=ref_xau,
        usd_inr=ref_inr,
        mcx_gold_inr=ref_mcx,
        customs_duty_pct=customs_duty_pct,
        local_premium_pct=local_premium_pct,
        calibration_offset_inr=calibration_offset_inr,
        actual_rate_source=actual_rate_source,
        timestamp_diff_seconds=diff_seconds,
    )
    db.add(snapshot)
    db.flush()
    return snapshot


def _resolve_session_name(
    db: Session,
    publication_date: str,
    requested_session: str,
    actual_22k_rate: float,
) -> str | None:
    """
    Prevent duplicate publication events for repeated fetches of the same published rate,
    while allowing verified new sessions (even with unchanged price) or intraday revisions.
    Returns None if this exact publication was already recorded.
    """
    existing_for_date = (
        db.query(ActualRatePublication)
        .filter(ActualRatePublication.publication_date == publication_date)
        .order_by(ActualRatePublication.id.asc())
        .all()
    )

    for row in existing_for_date:
        if row.session == requested_session:
            if abs(row.actual_22k_rate - actual_22k_rate) < 0.01:
                # Repeated fetch of exact same session & price -> ignore duplicate
                return None
            # Same session window but price changed -> record as intraday revision
            intraday_count = sum(
                1 for r in existing_for_date if r.session.startswith("intraday")
            )
            return f"intraday-{intraday_count + 1}"

    # Check if latest publication on same date already recorded this exact price under intraday
    if existing_for_date:
        latest = existing_for_date[-1]
        if (
            requested_session.startswith("intraday")
            and abs(latest.actual_22k_rate - actual_22k_rate) < 0.01
        ):
            return None

    return requested_session


def record_actual_publication_and_validate(
    db: Session,
    *,
    db_settings: AppSettings,
    publication_date: str,
    session: str,
    actual_22k_rate: float,
    actual_24k_rate: float | None,
    source: str,
    publication_timestamp: datetime | None,
    publication_timestamp_verified: bool,
    detection_timestamp: datetime,
    fallback_xau_usd: float,
    fallback_usd_inr: float,
) -> tuple[ActualRatePublication, PredictionValidation | None] | None:
    """
    Record a new actual Chennai rate publication, preserve prior predictions,
    evaluate lead-time checkpoints against predictions made BEFORE publication,
    and create the new ReferenceSnapshot for subsequent predictions.
    """
    resolved_session = _resolve_session_name(
        db, publication_date, session, actual_22k_rate
    )
    if resolved_session is None:
        return None

    prev_pub = (
        db.query(ActualRatePublication)
        .order_by(ActualRatePublication.detection_timestamp.desc(), ActualRatePublication.id.desc())
        .first()
    )
    previous_actual_22k = (
        prev_pub.actual_22k_rate
        if prev_pub is not None
        else db_settings.current_tn_22k_rate
    )

    effective_pub_time = _ensure_utc(publication_timestamp or detection_timestamp)

    # Create new ReferenceSnapshot (using market data at or before effective_pub_time)
    ref_snap = create_reference_snapshot(
        db,
        actual_22k_rate=actual_22k_rate,
        actual_24k_rate=actual_24k_rate,
        publication_date=publication_date,
        publication_timestamp=publication_timestamp,
        collection_timestamp=detection_timestamp,
        session=resolved_session,
        fallback_xau_usd=fallback_xau_usd,
        fallback_usd_inr=fallback_usd_inr,
        customs_duty_pct=db_settings.customs_duty_pct,
        local_premium_pct=db_settings.local_premium_pct,
        calibration_offset_inr=db_settings.calibration_offset_inr,
        actual_rate_source=source,
    )

    pub = ActualRatePublication(
        publication_date=publication_date,
        session=resolved_session,
        actual_22k_rate=actual_22k_rate,
        actual_24k_rate=actual_24k_rate,
        previous_actual_22k_rate=previous_actual_22k,
        source=source,
        publication_timestamp=_ensure_utc(publication_timestamp) if publication_timestamp else None,
        publication_timestamp_verified=publication_timestamp_verified,
        detection_timestamp=_ensure_utc(detection_timestamp),
        reference_snapshot_id=ref_snap.id,
        validation_report_sent=False,
    )
    db.add(pub)
    db.flush()

    db_settings.active_reference_id = ref_snap.id

    # Evaluate eligible predictions generated strictly BEFORE effective_pub_time
    min_window = (
        _ensure_utc(prev_pub.publication_timestamp or prev_pub.detection_timestamp)
        if prev_pub is not None
        else effective_pub_time - timedelta(hours=24)
    )

    selected_predictions: dict[str, RateHistory] = {}
    for cp_name, offset in CHECKPOINT_OFFSETS.items():
        if offset is None:
            continue
        cutoff = effective_pub_time - offset
        pred_row = (
            db.query(RateHistory)
            .filter(RateHistory.created_at <= cutoff)
            .order_by(RateHistory.created_at.desc())
            .first()
        )
        if pred_row is not None:
            selected_predictions[cp_name] = pred_row

    # Previous evening checkpoint (previous IST calendar day, >= 16:00 IST)
    pub_ist = effective_pub_time.astimezone(IST)
    prev_day_ist = (pub_ist - timedelta(days=1)).date()
    prev_eve_start = datetime(
        prev_day_ist.year, prev_day_ist.month, prev_day_ist.day, 16, 0, 0, tzinfo=IST
    ).astimezone(timezone.utc)
    prev_eve_end = datetime(
        prev_day_ist.year, prev_day_ist.month, prev_day_ist.day, 23, 59, 59, tzinfo=IST
    ).astimezone(timezone.utc)
    prev_eve_cutoff = min(prev_eve_end, effective_pub_time)
    if prev_eve_cutoff >= prev_eve_start:
        prev_eve_row = (
            db.query(RateHistory)
            .filter(
                RateHistory.created_at >= prev_eve_start,
                RateHistory.created_at <= prev_eve_cutoff,
            )
            .order_by(RateHistory.created_at.desc())
            .first()
        )
        if prev_eve_row is not None:
            selected_predictions["prev_evening"] = prev_eve_row

    # Earliest valid prediction for this target session
    earliest_row = (
        db.query(RateHistory)
        .filter(
            RateHistory.created_at >= min_window,
            RateHistory.created_at <= effective_pub_time,
        )
        .order_by(RateHistory.created_at.asc())
        .first()
    )
    if earliest_row is not None:
        selected_predictions["earliest_valid"] = earliest_row

    last_before_pub_val: PredictionValidation | None = None
    actual_dir = _direction_label(actual_22k_rate, previous_actual_22k)

    for cp_name, pred_row in selected_predictions.items():
        pred_ts = _ensure_utc(pred_row.created_at)
        signed_err = round(pred_row.expected_22k_1g - actual_22k_rate, 2)
        abs_err = round(abs(signed_err), 2)
        pct_err = round((abs_err / actual_22k_rate) * 100.0, 4) if actual_22k_rate > 0 else 0.0
        sov_err = round(abs_err * 8.0, 2)
        pred_dir = _direction_label(pred_row.expected_22k_1g, previous_actual_22k)
        dir_correct = pred_dir == actual_dir
        lead_mins = round(max(0.0, (effective_pub_time - pred_ts).total_seconds() / 60.0), 2)

        val_row = PredictionValidation(
            publication_id=pub.id,
            prediction_id=pred_row.id,
            checkpoint=cp_name,
            session=resolved_session,
            publication_date=publication_date,
            previous_actual_rate=previous_actual_22k,
            predicted_rate=pred_row.expected_22k_1g,
            baseline_predicted_rate=pred_row.baseline_predicted_22k,
            actual_rate=actual_22k_rate,
            signed_error=signed_err,
            absolute_error=abs_err,
            percentage_error=pct_err,
            error_per_sovereign=sov_err,
            predicted_direction=pred_dir,
            actual_direction=actual_dir,
            directional_correct=dir_correct,
            lead_time_minutes=lead_mins,
            prediction_generated_at=pred_ts,
            actual_published_at=effective_pub_time,
            model_version=pred_row.model_version or "v2.0-hybrid",
        )
        db.add(val_row)
        if cp_name == "last_before_pub":
            last_before_pub_val = val_row

    db.flush()
    return pub, last_before_pub_val


def _aggregate_bucket(rows: list[PredictionValidation]) -> dict:
    if not rows:
        return {
            "count": 0,
            "mae": 0.0,
            "rmse": 0.0,
            "mape": 0.0,
            "avg_bias": 0.0,
            "directional_accuracy_pct": 0.0,
            "avg_lead_time_minutes": 0.0,
            "best_error": 0.0,
            "worst_error": 0.0,
            "within_10_pct": 0.0,
            "within_25_pct": 0.0,
            "within_50_pct": 0.0,
            "within_100_pct": 0.0,
            "baseline_mae": None,
        }

    n = len(rows)
    abs_errors = [r.absolute_error for r in rows]
    signed_errors = [r.signed_error for r in rows]
    pct_errors = [r.percentage_error for r in rows]
    dir_hits = sum(1 for r in rows if r.directional_correct)
    leads = [r.lead_time_minutes for r in rows]

    baseline_errors = [
        abs(r.baseline_predicted_rate - r.actual_rate)
        for r in rows
        if r.baseline_predicted_rate is not None
    ]

    return {
        "count": n,
        "mae": round(sum(abs_errors) / n, 2),
        "rmse": round(math.sqrt(sum(e * e for e in signed_errors) / n), 2),
        "mape": round(sum(pct_errors) / n, 3),
        "avg_bias": round(sum(signed_errors) / n, 2),
        "directional_accuracy_pct": round((dir_hits / n) * 100.0, 1),
        "avg_lead_time_minutes": round(sum(leads) / n, 1),
        "best_error": round(min(abs_errors), 2),
        "worst_error": round(max(abs_errors), 2),
        "within_10_pct": round((sum(1 for e in abs_errors if e <= 10.0) / n) * 100.0, 1),
        "within_25_pct": round((sum(1 for e in abs_errors if e <= 25.0) / n) * 100.0, 1),
        "within_50_pct": round((sum(1 for e in abs_errors if e <= 50.0) / n) * 100.0, 1),
        "within_100_pct": round((sum(1 for e in abs_errors if e <= 100.0) / n) * 100.0, 1),
        "baseline_mae": (
            round(sum(baseline_errors) / len(baseline_errors), 2)
            if baseline_errors
            else None
        ),
    }


def compute_accuracy_summary(rows: list[PredictionValidation]) -> dict:
    """
    Compute accuracy metrics separately by session (morning, evening, intraday)
    and by lead-time checkpoint so metrics are never misleadingly conflated.
    """
    primary_rows = [r for r in rows if r.checkpoint == "last_before_pub"]

    by_session: dict[str, list[PredictionValidation]] = {}
    for r in primary_rows:
        session_key = "intraday" if r.session.startswith("intraday") else r.session
        by_session.setdefault(session_key, []).append(r)

    by_checkpoint: dict[str, list[PredictionValidation]] = {}
    for r in rows:
        by_checkpoint.setdefault(r.checkpoint, []).append(r)

    return {
        "overall": _aggregate_bucket(primary_rows),
        "by_session": {k: _aggregate_bucket(v) for k, v in by_session.items()},
        "by_lead_time": {k: _aggregate_bucket(v) for k, v in by_checkpoint.items()},
    }
