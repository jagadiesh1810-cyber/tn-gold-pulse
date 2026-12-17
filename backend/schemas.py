"""Pydantic request and response schemas for TN Gold Pulse API."""

from datetime import datetime, timezone
from typing import Annotated
from pydantic import BaseModel, Field, PlainSerializer


def _serialize_utc_dt(dt: datetime | None) -> str | None:
    if dt is None:
        return None
    if dt.tzinfo is None:
        dt = dt.replace(tzinfo=timezone.utc)
    return dt.astimezone(timezone.utc).isoformat()


UtcDateTime = Annotated[datetime, PlainSerializer(_serialize_utc_dt, return_type=str)]


class SettingsOut(BaseModel):
    current_tn_22k_rate: float
    current_tn_24k_rate: float
    target_alert_22k: float | None = None
    alerts_enabled: bool
    validation_reports_enabled: bool = True
    alert_mode: str = "repeat"
    auto_sync_chennai_rate: bool
    chennai_last_updated: str
    customs_duty_pct: float
    local_premium_pct: float
    calibration_offset_inr: float
    parameter_version: int = 1
    telegram_configured: bool = False
    updated_at: UtcDateTime | None = None

    model_config = {"from_attributes": True}


class SettingsUpdate(BaseModel):
    current_tn_22k_rate: float | None = Field(default=None, gt=0)
    current_tn_24k_rate: float | None = Field(default=None, gt=0)
    target_alert_22k: float | None = Field(default=None, gt=0)
    alerts_enabled: bool | None = None
    validation_reports_enabled: bool | None = None
    alert_mode: str | None = Field(default=None, pattern="^(one_time|repeat)$")
    auto_sync_chennai_rate: bool | None = None
    customs_duty_pct: float | None = Field(default=None, ge=0, le=100)
    local_premium_pct: float | None = Field(default=None, ge=0, le=100)
    calibration_offset_inr: float | None = Field(default=None, ge=-10000, le=10000)


class AlertLogOut(BaseModel):
    id: int
    alert_type: str
    expected_22k_1g: float
    target_alert_22k: float
    message: str
    delivered: bool
    delivery_status: str = "pending"
    retry_count: int = 0
    delivery_detail: str
    created_at: UtcDateTime

    model_config = {"from_attributes": True}


class RateHistoryOut(BaseModel):
    id: int
    xau_usd: float
    usd_inr: float
    expected_24k_1g: float
    expected_22k_1g: float
    predicted_sovereign_8g: float = 0.0
    current_tn_22k_rate: float
    diff_inr: float
    signal: str
    source: str
    baseline_predicted_22k: float | None = None
    reference_snapshot_id: int | None = None
    model_version: str = "v2.0-hybrid"
    data_freshness_status: str = "fresh"
    created_at: UtcDateTime

    model_config = {"from_attributes": True}


class PredictionBreakdown(BaseModel):
    xau_usd: float
    usd_inr: float
    base_24k_1g: float
    expected_24k_1g: float
    expected_22k_1g: float
    predicted_sovereign_8g: float = 0.0
    baseline_predicted_22k: float | None = None
    current_tn_22k_rate: float
    diff_inr: float
    signal: str
    signal_code: str
    data_source: str
    data_freshness_status: str = "fresh"
    chennai_last_updated: str = ""
    yesterday_tn_22k_rate: float | None = None
    yesterday_date: str = ""
    today_vs_yesterday_22k: float | None = None
    xau_change_pct: float | None = None
    fetched_at: UtcDateTime


class ChennaiHistoryRowOut(BaseModel):
    date: str
    rate_24k_1g: float
    rate_24k_8g: float
    rate_22k_1g: float
    rate_22k_8g: float
    change_22k_1g: float | None = None


class AlertTargetCreate(BaseModel):
    target_price: float = Field(gt=0)
    alert_mode: str = Field(default="one_time", pattern="^(one_time|repeat)$")


class AlertTargetUpdate(BaseModel):
    enabled: bool | None = None
    alert_mode: str | None = Field(default=None, pattern="^(one_time|repeat)$")


class AlertTargetOut(BaseModel):
    id: int
    target_price: float
    alert_mode: str
    enabled: bool
    status: str = "Active"
    trigger_count: int = 0
    last_seen_price: float | None = None
    last_evaluated_at: UtcDateTime | None = None
    last_triggered_at: UtcDateTime | None = None
    created_at: UtcDateTime

    model_config = {"from_attributes": True}


class DashboardResponse(BaseModel):
    prediction: PredictionBreakdown
    settings: SettingsOut
    alert_targets: list[AlertTargetOut] = []
    recent_alerts: list[AlertLogOut]
    rate_history: list[RateHistoryOut]
    chennai_history: list[ChennaiHistoryRowOut] = []


class TestAlertResponse(BaseModel):
    success: bool
    simulated: bool
    detail: str
    alert: AlertLogOut


class ActualPublicationOut(BaseModel):
    id: int
    publication_date: str
    session: str
    actual_22k_rate: float
    actual_24k_rate: float | None = None
    previous_actual_22k_rate: float | None = None
    source: str
    publication_timestamp: UtcDateTime | None = None
    publication_timestamp_verified: bool
    detection_timestamp: UtcDateTime
    reference_snapshot_id: int | None = None
    validation_report_sent: bool

    model_config = {"from_attributes": True}


class ValidationOut(BaseModel):
    id: int
    publication_id: int
    prediction_id: int | None = None
    checkpoint: str
    session: str
    publication_date: str
    previous_actual_rate: float
    predicted_rate: float
    baseline_predicted_rate: float | None = None
    actual_rate: float
    signed_error: float
    absolute_error: float
    percentage_error: float
    error_per_sovereign: float
    predicted_direction: str
    actual_direction: str
    directional_correct: bool
    lead_time_minutes: float
    prediction_generated_at: UtcDateTime
    actual_published_at: UtcDateTime
    model_version: str

    model_config = {"from_attributes": True}


class CalibrationHistoryOut(BaseModel):
    id: int
    version: int
    customs_duty_pct: float
    local_premium_pct: float
    calibration_offset_inr: float
    reason: str
    effective_from: UtcDateTime

    model_config = {"from_attributes": True}
