from fastapi import FastAPI
from sqlalchemy import text

from app.db import engine

app = FastAPI(title="Tartofu", version="0.1.0")


@app.get("/health")
def health() -> dict[str, str]:
    return {"status": "ok", "service": "tartofu"}


@app.get("/health/db")
def health_db() -> dict[str, bool]:
    with engine.connect() as conn:
        ok = conn.execute(text("SELECT 1")).scalar() == 1
    return {"db": ok}
