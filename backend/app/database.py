"""Database connection (MySQL) + tables.
SQLAlchemy ORM use karte hain: Python class = table, object = row."""
import logging
from datetime import datetime
from sqlalchemy import (create_engine, Column, Integer, Float, DateTime, String,
                        Index, UniqueConstraint, text)
from sqlalchemy.orm import declarative_base, sessionmaker
from sqlalchemy.engine import URL
from . import config

log = logging.getLogger("solar.db")
Base = declarative_base()


class Generation(Base):
    """Historical hourly data: asli (dataset wali) generation + weather."""
    __tablename__ = "generation_history"
    id = Column(Integer, primary_key=True, autoincrement=True)
    ts = Column(DateTime, nullable=False, unique=True, index=True)  # local time (IST)
    power_kw = Column(Float, nullable=False)
    temperature = Column(Float)
    humidity = Column(Float)
    cloud_cover = Column(Float)
    radiation = Column(Float)
    wind_speed = Column(Float)
    # pvgis = dataset (2019-2023), estimated = LSTM ne observed weather se estimate kiya (2024+)
    source = Column(String(16), nullable=False, default="pvgis", server_default="pvgis")


class Prediction(Base):
    """Model ki har prediction yahan save hoti hai (24h forecast runs)."""
    __tablename__ = "predictions"
    id = Column(Integer, primary_key=True, autoincrement=True)
    run_id = Column(String(32), index=True, nullable=False)
    created_at = Column(DateTime, default=datetime.utcnow)
    target_ts = Column(DateTime, nullable=False, index=True)
    predicted_kw = Column(Float, nullable=False)
    temperature = Column(Float)
    cloud_cover = Column(Float)
    radiation = Column(Float)
    __table_args__ = (UniqueConstraint("run_id", "target_ts", name="uq_run_ts"),)


def _mysql_url(with_db=True):
    return URL.create("mysql+pymysql", username=config.DB_USER, password=config.DB_PASSWORD,
                      host=config.DB_HOST, port=config.DB_PORT,
                      database=config.DB_NAME if with_db else None,
                      query={"charset": "utf8mb4"})


def _build_engine():
    try:
        # pehle database create karo agar nahi hai
        boot = create_engine(_mysql_url(False), connect_args={"connect_timeout": 5})
        with boot.begin() as c:
            c.execute(text(f"CREATE DATABASE IF NOT EXISTS `{config.DB_NAME}` "
                           "CHARACTER SET utf8mb4"))
        eng = create_engine(_mysql_url(), pool_pre_ping=True, pool_recycle=1800)
        with eng.connect():
            pass
        log.info("Connected to MySQL %s:%s/%s", config.DB_HOST, config.DB_PORT, config.DB_NAME)
        return eng, "mysql"
    except Exception as exc:  # noqa: BLE001
        if not config.ALLOW_SQLITE_FALLBACK:
            raise RuntimeError(f"MySQL connection failed: {exc}") from exc
        log.warning("MySQL unavailable (%s). Falling back to SQLite.", str(exc)[:120])
        config.DATA_DIR.mkdir(exist_ok=True)
        eng = create_engine(f"sqlite:///{config.DATA_DIR / 'solar.db'}",
                            connect_args={"check_same_thread": False})
        return eng, "sqlite"


engine, DB_KIND = _build_engine()
SessionLocal = sessionmaker(bind=engine, autoflush=False, autocommit=False)


def init_db():
    Base.metadata.create_all(engine)
    # purani table me 'source' column nahi hota -> add karo (simple migration)
    from sqlalchemy import inspect
    cols = [c["name"] for c in inspect(engine).get_columns("generation_history")]
    if "source" not in cols:
        with engine.begin() as c:
            c.execute(text("ALTER TABLE generation_history ADD COLUMN source VARCHAR(16) "
                           "NOT NULL DEFAULT 'pvgis'"))


def get_db():
    """FastAPI dependency: har request ko ek session milta hai, end me close."""
    db = SessionLocal()
    try:
        yield db
    finally:
        db.close()
