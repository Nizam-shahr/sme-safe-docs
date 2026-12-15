"""FastAPI application entry point."""

from fastapi import FastAPI

from app.api.auth import router as auth_router
from app.api.health import router as health_router
from app.api.me import router as me_router

app = FastAPI(title="SafeDocs API")
app.include_router(health_router)
app.include_router(auth_router)
app.include_router(me_router)
