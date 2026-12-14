from fastapi import APIRouter, Depends, File, Form, UploadFile
from sqlalchemy.orm import Session

from app.api.deps import db_session
from app.core.security import ensure_pdf_magic, ensure_size_limit, validate_upload_meta
from app.schemas.document import (
    DocumentPagesResponse,
    DocumentRead,
    DocumentType,
    ProcessResult,
)
from app.services import session_service

router = APIRouter(prefix="/sessions/{session_id}", tags=["documents"])


@router.post("/documents", response_model=list[DocumentRead])
async def upload_documents(
    session_id: str,
    files: list[UploadFile] = File(...),
    document_type: DocumentType = Form("diger"),
    db: Session = Depends(db_session),
) -> list[DocumentRead]:
    saved: list[DocumentRead] = []
    for file in files:
        filename = validate_upload_meta(file)
        data = await file.read()
        ensure_size_limit(data, filename)
        ensure_pdf_magic(data, filename)
        document = session_service.add_document(
            db, session_id, filename, data, document_type
        )
        saved.append(DocumentRead.model_validate(document))
    return saved


@router.get("/documents", response_model=list[DocumentRead])
def list_documents(session_id: str, db: Session = Depends(db_session)) -> list[DocumentRead]:
    session = session_service.get_session(db, session_id)
    return [DocumentRead.model_validate(item) for item in session.documents]


@router.get("/documents/{document_id}", response_model=DocumentRead)
def get_document(
    session_id: str, document_id: str, db: Session = Depends(db_session)
) -> DocumentRead:
    document = session_service.get_document(db, session_id, document_id)
    return DocumentRead.model_validate(document)


@router.get("/documents/{document_id}/pages", response_model=DocumentPagesResponse)
def get_document_pages(
    session_id: str, document_id: str, db: Session = Depends(db_session)
) -> DocumentPagesResponse:
    document, pages = session_service.document_pages(db, session_id, document_id)
    return DocumentPagesResponse(document=DocumentRead.model_validate(document), pages=pages)


@router.post("/process", response_model=ProcessResult)
def process_documents(session_id: str, db: Session = Depends(db_session)) -> ProcessResult:
    return session_service.process_session(db, session_id)
