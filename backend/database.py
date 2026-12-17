"""Database setup, Postgres/SQLite support, and safe non-destructive migrations."""

import logging
from collections.abc import Generator
from sqlalchemy import create_engine, inspect, text
from sqlalchemy.orm import DeclarativeBase, Session, sessionmaker

from config import get_settings

logger = logging.getLogger(__name__)
settings = get_settings()


def _normalize_db_url(url: str) -> str:
    """Normalize Postgres URLs for SQLAlchemy 2.x + psycopg2."""
    if url.startswith("postgres://"):
        return url.replace("postgres://", "postgresql+psycopg2://", 1)
    if url.startswith("postgresql://"):
        return url.replace("postgresql://", "postgresql+psycopg2://", 1)
    return url


db_url = _normalize_db_url(settings.database_url)
connect_args = {"check_same_thread": False} if db_url.startswith("sqlite") else {}

engine = create_engine(
    db_url,
    connect_args=connect_args,
    pool_pre_ping=True,
    future=True,
)

SessionLocal = sessionmaker(
    autocommit=False,
    autoflush=False,
    bind=engine,
    class_=Session,
)


class Base(DeclarativeBase):
    """Declarative base for ORM models."""


def get_db() -> Generator[Session, None, None]:
    """FastAPI dependency yielding a SQLAlchemy session."""
    db = SessionLocal()
    try:
        yield db
    finally:
        db.close()


def _safe_add_columns(target_engine, table_name: str, columns: dict[str, str]) -> None:
    """Add missing columns safely without dropping or altering existing rows."""
    inspector = inspect(target_engine)
    if not inspector.has_table(table_name):
        return

    existing_cols = {col["name"] for col in inspector.get_columns(table_name)}
    with target_engine.begin() as conn:
        for col_name, col_def in columns.items():
            if col_name not in existing_cols:
                stmt = f"ALTER TABLE {table_name} ADD COLUMN {col_name} {col_def}"
                conn.execute(text(stmt))
                logger.info("Migrated %s: added column %s", table_name, col_name)


def run_safe_migrations(target_engine=engine) -> None:
    """Create missing tables and safely add new columns to existing production tables."""
    import models  # noqa: F401

    Base.metadata.create_all(bind=target_engine)

    is_sqlite = str(target_engine.url).startswith("sqlite")
    ts_type = "DATETIME" if is_sqlite else "TIMESTAMP WITH TIME ZONE"
    bool_true = "1" if is_sqlite else "TRUE"

    _safe_add_columns(
        target_engine,
        "app_settings",
        {
            "validation_reports_enabled": f"BOOLEAN DEFAULT {bool_true}",
            "active_reference_id": "INTEGER",
            "parameter_version": "INTEGER DEFAULT 1",
        },
    )
    _safe_add_columns(
        target_engine,
        "rate_history",
        {
            "target_date": "VARCHAR(32) DEFAULT ''",
            "target_session": "VARCHAR(32) DEFAULT 'morning'",
            "predicted_sovereign_8g": "FLOAT DEFAULT 0.0",
            "current_tn_24k_rate": "FLOAT",
            "mcx_gold_inr": "FLOAT",
            "base_24k_1g": "FLOAT DEFAULT 0.0",
            "customs_duty_pct": "FLOAT DEFAULT 6.0",
            "local_premium_pct": "FLOAT DEFAULT 1.8",
            "calibration_offset_inr": "FLOAT DEFAULT 0.0",
            "baseline_predicted_22k": "FLOAT",
            "reference_snapshot_id": "INTEGER",
            "model_version": "VARCHAR(32) DEFAULT 'v2.0-hybrid'",
            "market_data_timestamp": ts_type,
            "data_freshness_status": "VARCHAR(32) DEFAULT 'fresh'",
        },
    )
    _safe_add_columns(
        target_engine,
        "alert_targets",
        {
            "status": "VARCHAR(24) DEFAULT 'Active'",
            "trigger_count": "INTEGER DEFAULT 0",
            "last_evaluated_at": ts_type,
        },
    )
    _safe_add_columns(
        target_engine,
        "alert_logs",
        {
            "delivery_status": "VARCHAR(32) DEFAULT 'pending'",
            "retry_count": "INTEGER DEFAULT 0",
        },
    )


def init_db() -> None:
    """Run safe migrations and seed default settings row if absent."""
    from models import AppSettings, CalibrationHistory

    run_safe_migrations(engine)

    with SessionLocal() as db:
        existing = db.query(AppSettings).filter(AppSettings.id == 1).first()
        if not existing:
            default_settings = AppSettings(
                id=1,
                current_tn_22k_rate=11710.0,
                current_tn_24k_rate=12775.0,
                target_alert_22k=None,
                alerts_enabled=True,
                validation_reports_enabled=True,
                alert_mode="repeat",
                auto_sync_chennai_rate=True,
                chennai_last_updated="",
                customs_duty_pct=6.0,
                local_premium_pct=1.8,
                calibration_offset_inr=0.0,
                parameter_version=1,
            )
            db.add(default_settings)
            db.add(
                CalibrationHistory(
                    version=1,
                    customs_duty_pct=6.0,
                    local_premium_pct=1.8,
                    calibration_offset_inr=0.0,
                    reason="initial_seed",
                )
            )
            db.commit()
