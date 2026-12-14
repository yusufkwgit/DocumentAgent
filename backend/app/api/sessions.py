from fastapi import APIRouter, Depends, status
from sqlalchemy.orm import Session

from app.api.deps import db_session
from app.schemas.session import SessionCreate, SessionDetail, SessionRead
from app.services import session_service

router = APIRouter(prefix="/sessions", tags=["sessions"])


def _to_read(session) -> SessionRead:
    return SessionRead(
        id=session.id,
        title=session.title,
        notes=session.notes,
        allow_external_llm=session.allow_external_llm,
        created_at=session.created_at,
        document_count=len(session.documents),
    )


@router.post("", response_model=SessionRead, status_code=status.HTTP_201_CREATED)
def create_session(payload: SessionCreate, db: Session = Depends(db_session)) -> SessionRead:
    session = session_service.create_session(db, payload)
    return _to_read(session)


@router.get("", response_model=list[SessionRead])
def list_sessions(db: Session = Depends(db_session)) -> list[SessionRead]:
    return [_to_read(item) for item in session_service.list_sessions(db)]


@router.get("/{session_id}", response_model=SessionDetail)
def get_session(session_id: str, db: Session = Depends(db_session)) -> SessionDetail:
    session = session_service.get_session(db, session_id)
    return SessionDetail(**_to_read(session).model_dump(), documents=session.documents)


@router.delete("/{session_id}", status_code=status.HTTP_204_NO_CONTENT)
def delete_session(session_id: str, db: Session = Depends(db_session)) -> None:
    session_service.delete_session(db, session_id)
