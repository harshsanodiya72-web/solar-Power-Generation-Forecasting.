"""FastAPI app entry point. Run: uvicorn app.main:app --reload  (backend/ folder se)"""
import logging
from fastapi import FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse
from fastapi.staticfiles import StaticFiles
from . import config
from .database import init_db, SessionLocal
from .routers.api import router
from .services import data_loader, recent

logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s: %(message)s")
app = FastAPI(title="Solar Power Generation Forecasting API", version="1.0.0",
              description="LSTM based 24h solar forecast + historical analytics")
app.add_middleware(CORSMiddleware, allow_origins=["*"], allow_methods=["GET"], allow_headers=["*"])


@app.on_event("startup")
def startup():
    init_db()
    db = SessionLocal()
    try:
        data_loader.load_history(db)
        data_loader.load_backtest(db)
    finally:
        db.close()
    recent.start_background_loop()   # background me data 'aaj' tak update hota rahega


@app.exception_handler(RequestValidationError)
async def validation_handler(request: Request, exc: RequestValidationError):
    msgs = [f"{'.'.join(str(x) for x in e['loc'][1:])}: {e['msg']}" for e in exc.errors()]
    return JSONResponse(status_code=422, content={"detail": "; ".join(msgs)})


@app.exception_handler(Exception)
async def unhandled(request: Request, exc: Exception):
    logging.getLogger("solar").exception("Unhandled error")
    return JSONResponse(status_code=500, content={"detail": "Internal server error"})


app.include_router(router)
# Frontend same server se serve hota hai -> CORS/URL ki jhanjhat nahi
app.mount("/", StaticFiles(directory=config.FRONTEND_DIR, html=True), name="frontend")
