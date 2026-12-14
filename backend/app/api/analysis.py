from fastapi import APIRouter, Depends
from sqlalchemy.orm import Session

from app.api.deps import db_session
from app.schemas.analysis import AnalysisResult
from app.schemas.qa import ConsentUpdate, QaRequest, QaResponse
from app.schemas.session import SessionRead
from app.services import qa_service, session_service

router = APIRouter(prefix="/sessions/{session_id}", tags=["analysis"])


@router.post("/consent", response_model=SessionRead)
def update_consent(
    session_id: str,
    payload: ConsentUpdate,
    db: Session = Depends(db_session),
) -> SessionRead:
    session = session_service.set_consent(db, session_id, payload.allow_external_llm)
    return SessionRead(
        id=session.id,
        title=session.title,
        notes=session.notes,
        allow_external_llm=session.allow_external_llm,
        created_at=session.created_at,
        document_count=len(session.documents),
    )


@router.post("/analyze", response_model=AnalysisResult)
def analyze(session_id: str, db: Session = Depends(db_session)) -> AnalysisResult:
    return session_service.analyze_session(db, session_id)


@router.get("/analysis", response_model=AnalysisResult)
def get_analysis(session_id: str, db: Session = Depends(db_session)) -> AnalysisResult:
    session_service.get_session(db, session_id)
    return session_service.get_analysis(session_id)


@router.post("/qa", response_model=QaResponse)
def ask_question(
    session_id: str,
    payload: QaRequest,
    db: Session = Depends(db_session),
) -> QaResponse:
    session = session_service.get_session(db, session_id)
    return qa_service.answer_question(
        session_id,
        payload.question.strip(),
        allow_external=session.allow_external_llm,
    )
