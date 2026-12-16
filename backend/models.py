"""SQLAlchemy ORM models for settings, rate history, and alert logs."""

from datetime import datetime, timezone
from sqlalchemy import Boolean, DateTime, Float, Integer, String, Text
from sqlalchemy.orm import Mapped, mapped_column

from database import Base


def utc_now() -> datetime:
    """Return timezone-aware UTC timestamp."""
    return datetime.now(timezone.utc)


class AppSettings(Base):
    """Persistent user calibration, tax parameters, and alert targets."""

    __tablename__ = "app_settings"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, default=1)
    current_tn_22k_rate: Mapped[float] = mapped_column(Float, default=11710.0)
    current_tn_24k_rate: Mapped[float] = mapped_column(Float, default=12775.0)
    target_alert_22k: Mapped[float | None] = mapped_column(Float, nullable=True, default=11650.0)
    alerts_enabled: Mapped[bool] = mapped_column(Boolean, default=True)
    alert_mode: Mapped[str] = mapped_column(String(16), default="repeat")
    auto_sync_chennai_rate: Mapped[bool] = mapped_column(Boolean, default=True)
    chennai_last_updated: Mapped[str] = mapped_column(String(64), default="")
    customs_duty_pct: Mapped[float] = mapped_column(Float, default=6.0)
    local_premium_pct: Mapped[float] = mapped_column(Float, default=1.8)
    calibration_offset_inr: Mapped[float] = mapped_column(Float, default=0.0)
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=utc_now, onupdate=utc_now
    )


class RateHistory(Base):
    """Historical snapshots of international rates and predicted TN gold rates."""

    __tablename__ = "rate_history"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    xau_usd: Mapped[float] = mapped_column(Float, nullable=False)
    usd_inr: Mapped[float] = mapped_column(Float, nullable=False)
    expected_24k_1g: Mapped[float] = mapped_column(Float, nullable=False)
    expected_22k_1g: Mapped[float] = mapped_column(Float, nullable=False)
    current_tn_22k_rate: Mapped[float] = mapped_column(Float, nullable=False)
    diff_inr: Mapped[float] = mapped_column(Float, nullable=False)
    signal: Mapped[str] = mapped_column(String(64), nullable=False)
    source: Mapped[str] = mapped_column(String(32), default="mock")
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=utc_now, index=True
    )


class AlertTarget(Base):
    """Individual user price alert target (supports multiple targets, unique by price)."""

    __tablename__ = "alert_targets"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    target_price: Mapped[float] = mapped_column(Float, unique=True, nullable=False)
    alert_mode: Mapped[str] = mapped_column(String(16), default="one_time")
    enabled: Mapped[bool] = mapped_column(Boolean, default=True)
    last_seen_price: Mapped[float | None] = mapped_column(
        Float, nullable=True, default=None
    )
    last_triggered_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True), nullable=True, default=None
    )
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=utc_now
    )


class AlertLog(Base):
    """Audit log of price alerts and test notifications."""

    __tablename__ = "alert_logs"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    alert_type: Mapped[str] = mapped_column(String(32), default="scheduled")
    expected_22k_1g: Mapped[float] = mapped_column(Float, nullable=False)
    target_alert_22k: Mapped[float] = mapped_column(Float, nullable=False)
    message: Mapped[str] = mapped_column(Text, nullable=False)
    delivered: Mapped[bool] = mapped_column(Boolean, default=False)
    delivery_detail: Mapped[str] = mapped_column(String(255), default="")
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=utc_now, index=True
    )
