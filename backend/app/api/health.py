from fastapi import APIRouter

from app.core.config import get_settings
from app.schemas.common import HealthResponse
from app.services.ocr_service import ocr_available

router = APIRouter()


@router.get("/health", response_model=HealthResponse)
def health() -> HealthResponse:
    settings = get_settings()
    return HealthResponse(
        status="ok",
        app=settings.app_name,
        ocr_available=ocr_available(),
        llm_provider=settings.llm_provider,
    )
