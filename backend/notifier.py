"""Telegram Bot notification sender with retry handling and rich IST formatting."""

import asyncio
import logging
import os
from dataclasses import dataclass
from datetime import datetime, timezone
from zoneinfo import ZoneInfo

import httpx

from config import get_settings

logger = logging.getLogger(__name__)
IST = ZoneInfo("Asia/Kolkata")


@dataclass(frozen=True)
class NotificationResult:
    """Result of attempting to dispatch a Telegram alert."""

    delivered: bool
    simulated: bool
    delivery_status: str
    retry_count: int
    detail: str


def format_ist_datetime(dt: datetime | None) -> str:
    """Format a UTC or naive datetime as DD/MM/YYYY HH:MM:SS AM/PM IST."""
    if dt is None:
        return "Unknown"
    if dt.tzinfo is None:
        dt = dt.replace(tzinfo=timezone.utc)
    return dt.astimezone(IST).strftime("%d/%m/%Y %I:%M:%S %p IST")


def format_ist_time(dt: datetime | None) -> str:
    """Format a datetime as HH:MM AM/PM IST."""
    if dt is None:
        return "Unknown"
    if dt.tzinfo is None:
        dt = dt.replace(tzinfo=timezone.utc)
    return dt.astimezone(IST).strftime("%I:%M %p IST")


def format_target_alert_message(
    *,
    target_price: float,
    previous_price: float,
    current_price: float,
    movement: float,
    direction: str,
    actual_chennai_22k: float,
    signal: str,
    alert_mode: str,
    alert_status: str,
    triggered_at: datetime,
    freshness_status: str,
    dashboard_url: str,
) -> str:
    """Build Section 2 formatted Telegram message for a target crossing event."""
    sign = "+" if movement > 0 else "-" if movement < 0 else ""
    mode_label = "One-Time" if alert_mode == "one_time" else "Every-Time"
    dir_label = f"{direction} Crossing" if direction in ("Upward", "Downward") else direction
    signal_short = signal.split(" ")[0] if signal else "NEUTRAL"

    return (
        f"<b>TN Gold Pulse – Target Price Hit</b>\n\n"
        f"Target: ₹{target_price:,.2f}/g\n"
        f"Previous Predicted Rate: ₹{previous_price:,.2f}/g\n"
        f"Current Predicted Rate: ₹{current_price:,.2f}/g\n"
        f"Movement: {sign}₹{abs(movement):,.2f}/g\n"
        f"Direction: {dir_label}\n"
        f"Actual Chennai 22K: ₹{actual_chennai_22k:,.2f}/g\n"
        f"Signal: {signal_short}\n"
        f"Mode: {mode_label}\n"
        f"Status: {alert_status}\n"
        f"Data Freshness: {freshness_status.capitalize()}\n"
        f"Triggered At: {format_ist_datetime(triggered_at)}\n\n"
        f"View Dashboard:\n{dashboard_url}"
    )


def format_validation_report_message(
    *,
    session: str,
    previous_actual_rate: float,
    last_prediction: float,
    actual_published_rate: float,
    predicted_movement: float,
    actual_movement: float,
    absolute_error: float,
    percentage_error: float,
    directional_correct: bool,
    lead_time_minutes: float,
    prediction_generated_at: datetime,
    actual_published_at: datetime,
    dashboard_url: str,
) -> str:
    """Build Section 10 formatted Telegram report when an actual rate is published."""
    session_title = session.capitalize()
    p_sign = "+" if predicted_movement > 0 else "-" if predicted_movement < 0 else ""
    a_sign = "+" if actual_movement > 0 else "-" if actual_movement < 0 else ""
    dir_text = "Correct" if directional_correct else "Incorrect"

    return (
        f"<b>TN Gold Pulse – {session_title} Rate Validation</b>\n\n"
        f"Previous Actual Rate: ₹{previous_actual_rate:,.2f}/g\n"
        f"Last Prediction Before Publication: ₹{last_prediction:,.2f}/g\n"
        f"Actual Published Rate: ₹{actual_published_rate:,.2f}/g\n"
        f"Predicted Movement: {p_sign}₹{abs(predicted_movement):,.2f}/g\n"
        f"Actual Movement: {a_sign}₹{abs(actual_movement):,.2f}/g\n"
        f"Prediction Error: ₹{absolute_error:,.2f}/g\n"
        f"Percentage Error: {percentage_error:.3f}%\n"
        f"Direction Prediction: {dir_text}\n"
        f"Prediction Lead Time: {int(round(lead_time_minutes))} minutes\n"
        f"Prediction Generated: {format_ist_time(prediction_generated_at)}\n"
        f"Actual Rate Published: {format_ist_time(actual_published_at)}\n"
        f"Prediction Status: Evaluated\n\n"
        f"View Prediction History:\n{dashboard_url}"
    )


async def send_telegram_alert(
    message: str,
    max_retries: int = 3,
    retry_delays: tuple[float, ...] = (0.5, 1.5),
) -> NotificationResult:
    """
    Send a message via Telegram Bot API with retry handling.
    Retries do NOT create duplicate alert trigger events; delivery is tracked on the event.
    """
    if os.getenv("TESTING", "").strip() == "1":
        return NotificationResult(
            delivered=True,
            simulated=True,
            delivery_status="simulated",
            retry_count=0,
            detail="Suppressed in isolated test environment",
        )

    settings = get_settings()
    token = settings.telegram_bot_token.strip()
    chat_id = settings.telegram_chat_id.strip()

    if not token or not chat_id:
        logger.info("Simulated Telegram alert (credentials not set): %s", message)
        return NotificationResult(
            delivered=True,
            simulated=True,
            delivery_status="simulated",
            retry_count=0,
            detail="Simulated locally (add TELEGRAM_BOT_TOKEN & TELEGRAM_CHAT_ID in .env for live Telegram)",
        )

    url = f"https://api.telegram.org/bot{token}/sendMessage"
    payload = {
        "chat_id": chat_id,
        "text": message,
        "parse_mode": "HTML",
        "disable_web_page_preview": True,
    }

    last_error = ""
    retries_used = 0
    for attempt in range(max_retries):
        try:
            async with httpx.AsyncClient(timeout=10.0) as client:
                resp = await client.post(url, json=payload)
                resp.raise_for_status()
            return NotificationResult(
                delivered=True,
                simulated=False,
                delivery_status="delivered",
                retry_count=retries_used,
                detail="Delivered via Telegram Bot API",
            )
        except Exception as exc:
            last_error = str(exc)
            logger.warning(
                "Telegram delivery attempt %d/%d failed: %s",
                attempt + 1,
                max_retries,
                exc,
            )
            if attempt < max_retries - 1:
                retries_used += 1
                delay = retry_delays[min(attempt, len(retry_delays) - 1)]
                await asyncio.sleep(delay)

    return NotificationResult(
        delivered=False,
        simulated=False,
        delivery_status="failed",
        retry_count=retries_used,
        detail=f"Telegram delivery error after {max_retries} attempts: {last_error}",
    )
