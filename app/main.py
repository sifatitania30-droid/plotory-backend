
from contextlib import asynccontextmanager

from fastapi import FastAPI, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse
from fastapi.staticfiles import StaticFiles
from pathlib import Path

from app import models, schemas
from app.database import (
    Base,
    engine,
    ensure_project_lifecycle_columns,
    migrate_legacy_continuity_findings,
    verify_database_encoding
)
from app.routers import auth, story, agent, conversation
from app.services.story import ServiceError
from app.config import settings


@asynccontextmanager
async def lifespan(app: FastAPI):
    verify_database_encoding(engine)
    Base.metadata.create_all(engine)
    ensure_project_lifecycle_columns(engine)
    migrate_legacy_continuity_findings(engine)
    yield


app = FastAPI(
    title="Plotory API",
    version="1.0.0",
    lifespan=lifespan
)

Path(settings.upload_dir).mkdir(parents=True, exist_ok=True)

app.mount(
    "/media",
    StaticFiles(directory=settings.upload_dir),
    name="media"
)


app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_methods=["*"],
    allow_headers=["*"]
)


@app.exception_handler(ServiceError)
async def service_error(
    request: Request,
    exc: ServiceError
):
    code = (
        404
        if "tidak ditemukan" in str(exc).lower()
        else 400
    )

    return JSONResponse(
        {"detail": str(exc)},
        status_code=code
    )


@app.get("/health", response_model=schemas.HealthOut)
def health():
    return {
        "status": "ok"
    }


for r in (
    auth.router,
    story.router,
    agent.router,
    conversation.router
):
    app.include_router(r)
