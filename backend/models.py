"""SQLAlchemy ORM models for settings, predictions, references, alerts, and validations."""

from datetime import datetime, timezone
from sqlalchemy import (
    Boolean,
    DateTime,
    Float,
    Integer,
    String,
    Text,
    UniqueConstraint,
)
from sqlalchemy.orm import Mapped, mapped_column

from database import Base


def utc_now() -> datetime:
    """Return timezone-aware UTC timestamp."""
    return datetime.now(timezone.utc)


class AppSettings(Base):
    """Persistent user calibration, tax parameters, and alert toggles."""

    __tablename__ = "app_settings"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, default=1)
    current_tn_22k_rate: Mapped[float] = mapped_column(Float, default=11710.0)
    current_tn_24k_rate: Mapped[float] = mapped_column(Float, default=12775.0)
    target_alert_22k: Mapped[float | None] = mapped_column(
        Float, nullable=True, default=None
    )
    alerts_enabled: Mapped[bool] = mapped_column(Boolean, default=True)
    validation_reports_enabled: Mapped[bool] = mapped_column(Boolean, default=True)
    alert_mode: Mapped[str] = mapped_column(String(16), default="repeat")
    auto_sync_chennai_rate: Mapped[bool] = mapped_column(Boolean, default=True)
    chennai_last_updated: Mapped[str] = mapped_column(String(64), default="")
    customs_duty_pct: Mapped[float] = mapped_column(Float, default=6.0)
    local_premium_pct: Mapped[float] = mapped_column(Float, default=1.8)
    calibration_offset_inr: Mapped[float] = mapped_column(Float, default=0.0)
    active_reference_id: Mapped[int | None] = mapped_column(
        Integer, nullable=True, default=None
    )
    parameter_version: Mapped[int] = mapped_column(Integer, default=1)
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=utc_now, onupdate=utc_now
    )


class ReferenceSnapshot(Base):
    """Immutable historical reference market snapshot captured at each actual rate publication."""

    __tablename__ = "reference_snapshots"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    actual_22k_rate: Mapped[float] = mapped_column(Float, nullable=False)
    actual_24k_rate: Mapped[float | None] = mapped_column(Float, nullable=True)
    publication_date: Mapped[str] = mapped_column(String(32), nullable=False)
    publication_timestamp: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True), nullable=True
    )
    collection_timestamp: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=utc_now, nullable=False
    )
    session: Mapped[str] = mapped_column(String(32), default="morning")
    xau_usd: Mapped[float] = mapped_column(Float, nullable=False)
    usd_inr: Mapped[float] = mapped_column(Float, nullable=False)
    mcx_gold_inr: Mapped[float | None] = mapped_column(Float, nullable=True)
    customs_duty_pct: Mapped[float] = mapped_column(Float, default=6.0)
    local_premium_pct: Mapped[float] = mapped_column(Float, default=1.8)
    calibration_offset_inr: Mapped[float] = mapped_column(Float, default=0.0)
    actual_rate_source: Mapped[str] = mapped_column(String(64), default="livechennai")
    timestamp_diff_seconds: Mapped[int] = mapped_column(Integer, default=0)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=utc_now, index=True
    )


class RateHistory(Base):
    """Continuous immutable prediction snapshots saved on every valid market refresh."""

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

    target_date: Mapped[str] = mapped_column(String(32), default="")
    target_session: Mapped[str] = mapped_column(String(32), default="morning")
    predicted_sovereign_8g: Mapped[float] = mapped_column(Float, default=0.0)
    current_tn_24k_rate: Mapped[float | None] = mapped_column(Float, nullable=True)
    mcx_gold_inr: Mapped[float | None] = mapped_column(Float, nullable=True)
    base_24k_1g: Mapped[float] = mapped_column(Float, default=0.0)
    customs_duty_pct: Mapped[float] = mapped_column(Float, default=6.0)
    local_premium_pct: Mapped[float] = mapped_column(Float, default=1.8)
    calibration_offset_inr: Mapped[float] = mapped_column(Float, default=0.0)
    baseline_predicted_22k: Mapped[float | None] = mapped_column(Float, nullable=True)
    reference_snapshot_id: Mapped[int | None] = mapped_column(Integer, nullable=True)
    model_version: Mapped[str] = mapped_column(String(32), default="v2.0-hybrid")
    market_data_timestamp: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True), nullable=True
    )
    data_freshness_status: Mapped[str] = mapped_column(String(32), default="fresh")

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
    status: Mapped[str] = mapped_column(String(24), default="Active")
    trigger_count: Mapped[int] = mapped_column(Integer, default=0)
    last_seen_price: Mapped[float | None] = mapped_column(
        Float, nullable=True, default=None
    )
    last_evaluated_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True), nullable=True, default=None
    )
    last_triggered_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True), nullable=True, default=None
    )
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=utc_now
    )


class AlertTriggerEvent(Base):
    """Immutable log of target crossing trigger events with idempotency protection."""

    __tablename__ = "alert_trigger_events"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    target_id: Mapped[int] = mapped_column(Integer, nullable=False, index=True)
    target_price: Mapped[float] = mapped_column(Float, nullable=False)
    previous_price: Mapped[float] = mapped_column(Float, nullable=False)
    current_price: Mapped[float] = mapped_column(Float, nullable=False)
    movement: Mapped[float] = mapped_column(Float, nullable=False)
    direction: Mapped[str] = mapped_column(String(16), nullable=False)
    alert_mode: Mapped[str] = mapped_column(String(16), nullable=False)
    alert_status: Mapped[str] = mapped_column(String(24), nullable=False)
    actual_22k_rate: Mapped[float] = mapped_column(Float, nullable=False)
    signal: Mapped[str] = mapped_column(String(64), nullable=False)
    freshness_status: Mapped[str] = mapped_column(String(32), default="fresh")
    idempotency_key: Mapped[str] = mapped_column(
        String(128), unique=True, nullable=False
    )
    delivery_status: Mapped[str] = mapped_column(String(32), default="pending")
    retry_count: Mapped[int] = mapped_column(Integer, default=0)
    delivery_detail: Mapped[str] = mapped_column(String(255), default="")
    triggered_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=utc_now, index=True
    )


class AlertLog(Base):
    """Audit log of price alerts, validation reports, and test notifications."""

    __tablename__ = "alert_logs"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    alert_type: Mapped[str] = mapped_column(String(32), default="scheduled")
    expected_22k_1g: Mapped[float] = mapped_column(Float, nullable=False)
    target_alert_22k: Mapped[float] = mapped_column(Float, nullable=False)
    message: Mapped[str] = mapped_column(Text, nullable=False)
    delivered: Mapped[bool] = mapped_column(Boolean, default=False)
    delivery_status: Mapped[str] = mapped_column(String(32), default="pending")
    retry_count: Mapped[int] = mapped_column(Integer, default=0)
    delivery_detail: Mapped[str] = mapped_column(String(255), default="")
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=utc_now, index=True
    )


class ActualRatePublication(Base):
    """Verified Chennai retail gold rate publications (morning, evening, intraday)."""

    __tablename__ = "actual_rate_publications"
    __table_args__ = (
        UniqueConstraint("publication_date", "session", name="uq_pub_date_session"),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    publication_date: Mapped[str] = mapped_column(String(32), nullable=False, index=True)
    session: Mapped[str] = mapped_column(String(32), nullable=False)
    actual_22k_rate: Mapped[float] = mapped_column(Float, nullable=False)
    actual_24k_rate: Mapped[float | None] = mapped_column(Float, nullable=True)
    previous_actual_22k_rate: Mapped[float | None] = mapped_column(Float, nullable=True)
    source: Mapped[str] = mapped_column(String(64), default="livechennai")
    publication_timestamp: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True), nullable=True
    )
    publication_timestamp_verified: Mapped[bool] = mapped_column(Boolean, default=False)
    detection_timestamp: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=utc_now, nullable=False
    )
    reference_snapshot_id: Mapped[int | None] = mapped_column(Integer, nullable=True)
    validation_report_sent: Mapped[bool] = mapped_column(Boolean, default=False)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=utc_now, index=True
    )


class PredictionValidation(Base):
    """Validation records comparing pre-publication predictions against actual rates."""

    __tablename__ = "prediction_validations"
    __table_args__ = (
        UniqueConstraint("publication_id", "checkpoint", name="uq_pub_checkpoint"),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    publication_id: Mapped[int] = mapped_column(Integer, nullable=False, index=True)
    prediction_id: Mapped[int | None] = mapped_column(Integer, nullable=True)
    checkpoint: Mapped[str] = mapped_column(String(32), nullable=False)
    session: Mapped[str] = mapped_column(String(32), nullable=False)
    publication_date: Mapped[str] = mapped_column(String(32), nullable=False)
    previous_actual_rate: Mapped[float] = mapped_column(Float, nullable=False)
    predicted_rate: Mapped[float] = mapped_column(Float, nullable=False)
    baseline_predicted_rate: Mapped[float | None] = mapped_column(Float, nullable=True)
    actual_rate: Mapped[float] = mapped_column(Float, nullable=False)
    signed_error: Mapped[float] = mapped_column(Float, nullable=False)
    absolute_error: Mapped[float] = mapped_column(Float, nullable=False)
    percentage_error: Mapped[float] = mapped_column(Float, nullable=False)
    error_per_sovereign: Mapped[float] = mapped_column(Float, nullable=False)
    predicted_direction: Mapped[str] = mapped_column(String(16), nullable=False)
    actual_direction: Mapped[str] = mapped_column(String(16), nullable=False)
    directional_correct: Mapped[bool] = mapped_column(Boolean, nullable=False)
    lead_time_minutes: Mapped[float] = mapped_column(Float, nullable=False)
    prediction_generated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False
    )
    actual_published_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False
    )
    model_version: Mapped[str] = mapped_column(String(32), default="v2.0-hybrid")
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=utc_now, index=True
    )


class CalibrationHistory(Base):
    """Immutable audit log of calibration parameter versions."""

    __tablename__ = "calibration_history"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    version: Mapped[int] = mapped_column(Integer, nullable=False)
    customs_duty_pct: Mapped[float] = mapped_column(Float, nullable=False)
    local_premium_pct: Mapped[float] = mapped_column(Float, nullable=False)
    calibration_offset_inr: Mapped[float] = mapped_column(Float, nullable=False)
    reason: Mapped[str] = mapped_column(String(64), default="manual")
    effective_from: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=utc_now, nullable=False
    )
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=utc_now, index=True
    )
