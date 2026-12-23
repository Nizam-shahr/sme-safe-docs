"""FastAPI application entry point."""

from collections.abc import AsyncIterator
from contextlib import asynccontextmanager

from fastapi import FastAPI

from app.api.auth import router as auth_router
from app.api.health import router as health_router
from app.api.me import router as me_router
from app.config import get_settings


@asynccontextmanager
async def lifespan(_app: FastAPI) -> AsyncIterator[None]:
    """Check settings, including the PII vault key, before serving any request."""
    get_settings()
    yield


app = FastAPI(title="SafeDocs API", lifespan=lifespan)
app.include_router(health_router)
app.include_router(auth_router)
app.include_router(me_router)
