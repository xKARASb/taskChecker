"""Aggregate routers.

Add a feature router with one ``include_router`` call. Give it its own prefix
(``/api/auth``, ``/api/tasks``, ...). Leave ``/health`` unprefixed.
"""

from fastapi import APIRouter

from app.api.health import router as health_router

api_router = APIRouter()
api_router.include_router(health_router)
