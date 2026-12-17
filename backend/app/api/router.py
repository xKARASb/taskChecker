"""Aggregate routers.

Add a feature router with one ``include_router`` call. Give it its own prefix
(``/api/auth``, ``/api/tasks``, ...). Leave ``/health`` unprefixed.
"""

from fastapi import APIRouter

from app.api import rubrics, submissions
from app.api import tasks as task_routes
from app.api.auth import router as auth_router
from app.api.health import router as health_router

api_router = APIRouter()
api_router.include_router(health_router)
api_router.include_router(auth_router)
api_router.include_router(task_routes.router)
api_router.include_router(task_routes.public_router)
api_router.include_router(rubrics.router)
api_router.include_router(submissions.router)
api_router.include_router(submissions.public_router)
api_router.include_router(submissions.student_router)
