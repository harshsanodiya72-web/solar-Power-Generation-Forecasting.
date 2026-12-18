"""Manual (re)load: python -m scripts.load_db"""
from app.database import init_db, SessionLocal, DB_KIND
from app.services import data_loader

init_db()
db = SessionLocal()
print("DB:", DB_KIND)
print("history rows:", data_loader.load_history(db, force=True))
print("backtest rows:", data_loader.load_backtest(db, force=True))
