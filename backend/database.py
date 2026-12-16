"""SQLite database setup and session management via SQLAlchemy."""

from collections.abc import Generator
from sqlalchemy import create_engine
from sqlalchemy.orm import DeclarativeBase, Session, sessionmaker

from config import get_settings

settings = get_settings()

connect_args = (
    {"check_same_thread": False} if settings.database_url.startswith("sqlite") else {}
)

engine = create_engine(
    settings.database_url,
    connect_args=connect_args,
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


def init_db() -> None:
    """Create database tables and seed default settings row if absent."""
    from models import AppSettings  # noqa: F401

    Base.metadata.create_all(bind=engine)

    with SessionLocal() as db:
        existing = db.query(AppSettings).filter(AppSettings.id == 1).first()
        if not existing:
            default_settings = AppSettings(
                id=1,
                current_tn_22k_rate=11710.0,
                current_tn_24k_rate=12775.0,
                target_alert_22k=11650.0,
                alerts_enabled=True,
                alert_mode="repeat",
                auto_sync_chennai_rate=True,
                chennai_last_updated="",
                customs_duty_pct=6.0,
                local_premium_pct=1.8,
                calibration_offset_inr=0.0,
            )
            db.add(default_settings)
            db.commit()
