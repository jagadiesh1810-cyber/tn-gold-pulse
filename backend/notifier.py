"""Telegram Bot notification sender with graceful local simulation fallback."""

import logging
from dataclasses import dataclass

import httpx

from config import get_settings

logger = logging.getLogger(__name__)


@dataclass(frozen=True)
class NotificationResult:
    """Result of attempting to dispatch a Telegram alert."""

    delivered: bool
    simulated: bool
    detail: str


async def send_telegram_alert(message: str) -> NotificationResult:
    """
    Send a message via Telegram Bot API if credentials are configured.
    When credentials are missing, logs locally and reports simulated delivery.
    """
    settings = get_settings()
    token = settings.telegram_bot_token.strip()
    chat_id = settings.telegram_chat_id.strip()

    if not token or not chat_id:
        logger.info("Simulated Telegram alert (credentials not set): %s", message)
        return NotificationResult(
            delivered=True,
            simulated=True,
            detail="Simulated locally (add TELEGRAM_BOT_TOKEN & TELEGRAM_CHAT_ID in .env for live Telegram)",
        )

    url = f"https://api.telegram.org/bot{token}/sendMessage"
    payload = {
        "chat_id": chat_id,
        "text": message,
        "parse_mode": "HTML",
    }

    try:
        async with httpx.AsyncClient(timeout=10.0) as client:
            resp = await client.post(url, json=payload)
            resp.raise_for_status()
        return NotificationResult(
            delivered=True,
            simulated=False,
            detail="Delivered via Telegram Bot API",
        )
    except Exception as exc:
        logger.error("Failed to send Telegram alert: %s", exc)
        return NotificationResult(
            delivered=False,
            simulated=False,
            detail=f"Telegram delivery error: {exc}",
        )
