"""Live market & Chennai MJDMA data fetcher with TTL caching and offline fallback."""

import logging
import math
import re
import time
from dataclasses import dataclass
from datetime import datetime, timezone
from zoneinfo import ZoneInfo

import httpx

from config import get_settings

logger = logging.getLogger(__name__)
IST = ZoneInfo("Asia/Kolkata")

DEFAULT_MOCK_XAU_USD = 3690.0
DEFAULT_MOCK_USD_INR = 92.0

_SPOT_CACHE_TTL_SECONDS = 60
_CHENNAI_CACHE_TTL_SECONDS = 600

_spot_cache: tuple[float, "MarketRates"] | None = None
_chennai_cache: tuple[float, "ChennaiBoardRate"] | None = None


@dataclass(frozen=True)
class MarketRates:
    """Spot gold and forex rates with source metadata."""

    xau_usd: float
    usd_inr: float
    source: str
    fetched_at: datetime
    xau_change_pct: float | None = None


@dataclass(frozen=True)
class ChennaiHistoryRow:
    """Single day's Chennai MJDMA 24K & 22K rate row."""

    date: str
    rate_24k_1g: float
    rate_24k_8g: float
    rate_22k_1g: float
    rate_22k_8g: float
    change_22k_1g: float | None = None


@dataclass(frozen=True)
class ChennaiBoardRate:
    """Today's and yesterday's official Chennai MJDMA board rates."""

    rate_24k_1g: float
    rate_22k_1g: float
    last_updated: str
    date_label: str
    yesterday_24k_1g: float | None = None
    yesterday_22k_1g: float | None = None
    yesterday_date: str = ""
    history: tuple[ChennaiHistoryRow, ...] = ()
    publication_timestamp: datetime | None = None
    publication_timestamp_verified: bool = False


def parse_chennai_timestamp_ist(
    last_updated_str: str,
) -> tuple[datetime | None, bool]:
    """Parse LiveChennai timestamp string ('16/12/2026 9:39:05 AM') into UTC datetime."""
    cleaned = (last_updated_str or "").strip()
    for fmt in ("%d/%m/%Y %I:%M:%S %p", "%d/%m/%Y %I:%M %p", "%d/%b/%Y %I:%M %p"):
        try:
            naive = datetime.strptime(cleaned, fmt)
            ist_dt = naive.replace(tzinfo=IST)
            return ist_dt.astimezone(timezone.utc), True
        except ValueError:
            continue
    return None, False


def infer_session_from_ist(dt_utc: datetime | None) -> str:
    """Infer Chennai retail rate session (morning, intraday, evening) from IST hour."""
    if dt_utc is None:
        dt_utc = datetime.now(timezone.utc)
    if dt_utc.tzinfo is None:
        dt_utc = dt_utc.replace(tzinfo=timezone.utc)
    ist_hour = dt_utc.astimezone(IST).hour
    if ist_hour < 13:
        return "morning"
    if ist_hour < 17:
        return "intraday"
    return "evening"


def assess_market_freshness(
    rates: "MarketRates",
    stale_seconds: int = 900,
) -> tuple[bool, str]:
    """
    Validate that market data is live, positive, and within freshness window.
    Returns (is_valid_for_production_alerts, freshness_status).
    """
    if rates.xau_usd <= 0 or rates.usd_inr <= 0:
        return False, "invalid"
    if rates.source != "live":
        return False, "simulated" if rates.source == "mock" else "partial"

    fetched = rates.fetched_at
    if fetched.tzinfo is None:
        fetched = fetched.replace(tzinfo=timezone.utc)
    age = (datetime.now(timezone.utc) - fetched).total_seconds()
    if age > stale_seconds:
        return False, "stale"
    return True, "fresh"


def _mock_rates() -> tuple[float, float]:
    """Generate fallback rates only when live network feeds are unreachable."""
    t = time.time() / 300.0
    xau_usd = round(DEFAULT_MOCK_XAU_USD + math.sin(t) * 4.5, 2)
    usd_inr = round(DEFAULT_MOCK_USD_INR + math.cos(t * 0.7) * 0.08, 4)
    return xau_usd, usd_inr


async def _fetch_xau_usd(client: httpx.AsyncClient, api_key: str) -> float | None:
    """Fetch live XAU/USD spot price (GoldAPI key if provided, else keyless Gold-API)."""
    if api_key:
        try:
            resp = await client.get(
                "https://www.goldapi.io/api/XAU/USD",
                headers={"x-access-token": api_key, "Content-Type": "application/json"},
            )
            resp.raise_for_status()
            price = resp.json().get("price")
            if isinstance(price, (int, float)) and price > 0:
                return float(price)
        except Exception as exc:
            logger.warning("GoldAPI.io fetch failed, trying keyless feed: %s", exc)

    try:
        resp = await client.get("https://api.gold-api.com/price/XAU")
        resp.raise_for_status()
        price = resp.json().get("price")
        if isinstance(price, (int, float)) and price > 0:
            return float(price)
    except Exception as exc:
        logger.warning("Keyless Gold-API fetch failed: %s", exc)

    return None


async def _fetch_usd_inr(client: httpx.AsyncClient, api_key: str) -> float | None:
    """Fetch live USD/INR exchange rate (ExchangeRate-API key if provided, else open.er-api)."""
    if api_key:
        try:
            resp = await client.get(
                f"https://v6.exchangerate-api.com/v6/{api_key}/pair/USD/INR"
            )
            resp.raise_for_status()
            rate = resp.json().get("conversion_rate")
            if isinstance(rate, (int, float)) and rate > 0:
                return float(rate)
        except Exception as exc:
            logger.warning("Paid Forex API fetch failed, trying open feed: %s", exc)

    # Primary keyless real-time intraday FX spot via Yahoo Finance (INR=X)
    try:
        resp = await client.get(
            "https://query1.finance.yahoo.com/v8/finance/chart/INR=X?interval=1m&range=1d"
        )
        resp.raise_for_status()
        meta = resp.json()["chart"]["result"][0]["meta"]
        price = meta.get("regularMarketPrice")
        if isinstance(price, (int, float)) and price > 0:
            return float(price)
    except Exception as exc:
        logger.warning("Yahoo FX (INR=X) fetch failed, trying daily fallback: %s", exc)

    for url, extractor in [
        (
            "https://open.er-api.com/v6/latest/USD",
            lambda d: d.get("rates", {}).get("INR"),
        ),
        (
            "https://api.frankfurter.app/latest?from=USD&to=INR",
            lambda d: d.get("rates", {}).get("INR"),
        ),
    ]:
        try:
            resp = await client.get(url)
            resp.raise_for_status()
            rate = extractor(resp.json())
            if isinstance(rate, (int, float)) and rate > 0:
                return float(rate)
        except Exception as exc:
            logger.warning("Forex feed %s failed: %s", url, exc)

    return None


async def _fetch_xau_change_pct(client: httpx.AsyncClient) -> float | None:
    """Fetch 24h gold futures percentage change from Yahoo Finance (GC=F)."""
    try:
        resp = await client.get(
            "https://query1.finance.yahoo.com/v8/finance/chart/GC=F?interval=1m&range=1d"
        )
        resp.raise_for_status()
        meta = resp.json()["chart"]["result"][0]["meta"]
        price = meta.get("regularMarketPrice")
        prev = meta.get("chartPreviousClose")
        if (
            isinstance(price, (int, float))
            and isinstance(prev, (int, float))
            and prev > 0
        ):
            return round(((price - prev) / prev) * 100.0, 2)
    except Exception:
        pass
    return None


async def fetch_market_rates(force_refresh: bool = False) -> MarketRates:
    """Fetch live XAU/USD and USD/INR rates with 60s caching and offline fallback."""
    global _spot_cache
    now_mono = time.monotonic()

    if (
        not force_refresh
        and _spot_cache is not None
        and (now_mono - _spot_cache[0]) < _SPOT_CACHE_TTL_SECONDS
    ):
        return _spot_cache[1]

    settings = get_settings()
    mock_xau, mock_inr = _mock_rates()

    async with httpx.AsyncClient(
        timeout=8.0,
        follow_redirects=True,
        headers={"User-Agent": "Mozilla/5.0 (TN-Gold-Pulse/1.0)"},
    ) as client:
        xau_usd = await _fetch_xau_usd(client, settings.gold_api_key.strip())
        usd_inr = await _fetch_usd_inr(client, settings.forex_api_key.strip())
        xau_change_pct = await _fetch_xau_change_pct(client)

    live_gold = xau_usd is not None
    live_forex = usd_inr is not None

    if live_gold and live_forex:
        source = "live"
    elif live_gold or live_forex:
        source = "partial"
    else:
        source = "mock"

    result = MarketRates(
        xau_usd=round(xau_usd, 2) if xau_usd is not None else mock_xau,
        usd_inr=round(usd_inr, 4) if usd_inr is not None else mock_inr,
        source=source,
        fetched_at=datetime.now(timezone.utc),
        xau_change_pct=xau_change_pct,
    )
    _spot_cache = (now_mono, result)
    return result


async def fetch_historical_spot_near(
    target_dt: datetime,
) -> tuple[float | None, float | None]:
    """
    Fetch historical (xau_usd, usd_inr) at or strictly before target_dt using Yahoo Finance
    5m/1m candles (never using future candles after target_dt).
    """
    if target_dt.tzinfo is None:
        target_dt = target_dt.replace(tzinfo=timezone.utc)
    target_ts = int(target_dt.timestamp())

    async def _latest_before(client: httpx.AsyncClient, symbol: str) -> float | None:
        try:
            resp = await client.get(
                f"https://query1.finance.yahoo.com/v8/finance/chart/{symbol}?interval=5m&range=5d"
            )
            resp.raise_for_status()
            res = resp.json()["chart"]["result"][0]
            timestamps = res.get("timestamp", [])
            closes = res.get("indicators", {}).get("quote", [{}])[0].get("close", [])
            candidates = [
                (ts, cl)
                for ts, cl in zip(timestamps, closes)
                if cl is not None and ts <= target_ts
            ]
            if candidates:
                return round(float(candidates[-1][1]), 4)
        except Exception as exc:
            logger.warning("Historical candle fetch failed for %s: %s", symbol, exc)
        return None

    async with httpx.AsyncClient(
        timeout=8.0,
        follow_redirects=True,
        headers={"User-Agent": "Mozilla/5.0 (TN-Gold-Pulse/1.0)"},
    ) as client:
        # Only fetch INR=X (spot FX). Do NOT use GC=F futures for XAU/USD because
        # COMEX futures trade at a ~$15-$20 basis premium over Spot XAU/USD.
        hist_inr = await _latest_before(client, "INR=X")

    return None, hist_inr


async def fetch_chennai_gold_rate(
    force_refresh: bool = False,
) -> ChennaiBoardRate | None:
    """Fetch today's official Chennai MJDMA 24K & 22K 1g rates from LiveChennai."""
    global _chennai_cache
    now_mono = time.monotonic()

    if (
        not force_refresh
        and _chennai_cache is not None
        and (now_mono - _chennai_cache[0]) < _CHENNAI_CACHE_TTL_SECONDS
    ):
        return _chennai_cache[1]

    try:
        async with httpx.AsyncClient(
            timeout=10.0,
            follow_redirects=True,
            headers={"User-Agent": "Mozilla/5.0 (TN-Gold-Pulse/1.0)"},
        ) as client:
            resp = await client.get("https://www.livechennai.com/gold_silverrate.asp")
            resp.raise_for_status()
            html = resp.text

        time_match = re.search(r"Last Update Time:\s*([^<\n]+)", html)
        last_updated = time_match.group(1).strip() if time_match else ""

        idx = html.find("Pure Gold (24 k)")
        if idx == -1:
            return None

        text_block = re.sub(r"<[^>]+>", " ", html[idx : idx + 8000])
        text_block = re.sub(r"\s+", " ", text_block)

        # Matches rows like: "16/Dec/2026 12,775 102,200 11,710 93,680"
        rows = re.findall(
            r"(\d{1,2}/[A-Za-z]{3}/\d{4})\s+([\d,]+)\s+([\d,]+)\s+([\d,]+)\s+([\d,]+)",
            text_block,
        )
        if not rows:
            return None

        date_label = rows[0][0]
        rate_24k_1g = float(rows[0][1].replace(",", ""))
        rate_22k_1g = float(rows[0][3].replace(",", ""))

        yesterday_date = rows[1][0] if len(rows) > 1 else ""
        yesterday_24k_1g = float(rows[1][1].replace(",", "")) if len(rows) > 1 else None
        yesterday_22k_1g = float(rows[1][3].replace(",", "")) if len(rows) > 1 else None

        history_rows: list[ChennaiHistoryRow] = []
        for idx_row, r in enumerate(rows[:10]):
            r_24k_1g = float(r[1].replace(",", ""))
            r_24k_8g = float(r[2].replace(",", ""))
            r_22k_1g = float(r[3].replace(",", ""))
            r_22k_8g = float(r[4].replace(",", ""))
            prev_22k = (
                float(rows[idx_row + 1][3].replace(",", ""))
                if idx_row + 1 < len(rows)
                else None
            )
            change_22k = (
                round(r_22k_1g - prev_22k, 2) if prev_22k is not None else None
            )
            history_rows.append(
                ChennaiHistoryRow(
                    date=r[0],
                    rate_24k_1g=r_24k_1g,
                    rate_24k_8g=r_24k_8g,
                    rate_22k_1g=r_22k_1g,
                    rate_22k_8g=r_22k_8g,
                    change_22k_1g=change_22k,
                )
            )

        pub_dt, pub_verified = parse_chennai_timestamp_ist(last_updated)
        board = ChennaiBoardRate(
            rate_24k_1g=rate_24k_1g,
            rate_22k_1g=rate_22k_1g,
            last_updated=last_updated or date_label,
            date_label=date_label,
            yesterday_24k_1g=yesterday_24k_1g,
            yesterday_22k_1g=yesterday_22k_1g,
            yesterday_date=yesterday_date,
            history=tuple(history_rows),
            publication_timestamp=pub_dt,
            publication_timestamp_verified=pub_verified,
        )
        _chennai_cache = (now_mono, board)
        return board
    except Exception as exc:
        logger.warning("Chennai board rate fetch failed: %s", exc)
        return None
