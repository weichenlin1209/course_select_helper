"""FastAPI application entry point."""
from __future__ import annotations

import logging
from contextlib import asynccontextmanager
from pathlib import Path

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware
from fastapi.staticfiles import StaticFiles

from .api import audit, backup, courses, gates, rulesets, timetable
from .config import settings
from .db import SessionLocal
from .seed import seed_rulesets

log = logging.getLogger("course_helper")


@asynccontextmanager
async def lifespan(app: FastAPI):
    async with SessionLocal() as session:
        created = await seed_rulesets(session)
    if created:
        log.info("seeded rulesets: %s", created)
    yield


app = FastAPI(title=settings.app_title, version="0.1.0", lifespan=lifespan)

app.add_middleware(
    CORSMiddleware,
    allow_origins=settings.cors_origins,
    allow_credentials=False,
    allow_methods=["*"],
    allow_headers=["*"],
)

app.include_router(courses.router)
app.include_router(rulesets.router)
app.include_router(audit.router)
app.include_router(gates.router)
app.include_router(backup.router)
app.include_router(timetable.router)


@app.get("/api/health", tags=["meta"])
async def health() -> dict[str, str]:
    return {"status": "ok"}


static_dir: Path | None = settings.static_dir
if static_dir and (static_dir / "index.html").exists():
    app.mount("/", StaticFiles(directory=str(static_dir), html=True), name="static")
