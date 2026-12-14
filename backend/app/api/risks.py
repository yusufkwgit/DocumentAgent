from fastapi import APIRouter, Depends
from sqlalchemy.orm import Session

from app.api.deps import db_session
from app.schemas.risk import RiskAnalysisResult
from app.services import session_service

router = APIRouter(prefix="/sessions/{session_id}", tags=["risks"])


@router.post("/risks", response_model=RiskAnalysisResult)
def analyze_risks(session_id: str, db: Session = Depends(db_session)) -> RiskAnalysisResult:
    return session_service.analyze_risks_session(db, session_id)


@router.get("/risks", response_model=RiskAnalysisResult)
def get_risks(session_id: str, db: Session = Depends(db_session)) -> RiskAnalysisResult:
    session_service.get_session(db, session_id)
    return session_service.get_risks(session_id)
