from fastapi import APIRouter

from app.api import analysis, documents, health, reports, risks, sessions

api_router = APIRouter()
api_router.include_router(health.router)
api_router.include_router(sessions.router)
api_router.include_router(documents.router)
api_router.include_router(analysis.router)
api_router.include_router(risks.router)
api_router.include_router(reports.router)
