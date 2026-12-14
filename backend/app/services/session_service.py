from sqlalchemy import select
from sqlalchemy.orm import Session, selectinload

from app.core.config import get_settings
from app.core.exceptions import (
    DocumentNotFoundError,
    FileLimitError,
    SessionNotFoundError,
)
from app.models.document import Document
from app.models.session import AnalysisSession
from app.schemas.document import DocumentRead, DocumentType, PageExtract, ProcessResult
from app.schemas.session import SessionCreate
from app.services.pdf_service import extract_pages, inspect_pdf
from app.core.exceptions import AnalysisNotReadyError
from app.schemas.analysis import AnalysisResult
from app.schemas.risk import RiskAnalysisResult
from app.services.analysis_service import index_session, load_analysis, run_analysis
from app.services.report_service import generate_report_pdf
from app.services.risk_service import load_risks, run_risk_analysis
from app.services.storage_service import (
    delete_session_files,
    load_pages,
    save_pages,
    store_pdf,
)
from app.services.vector_store import delete_collection


def create_session(db: Session, payload: SessionCreate) -> AnalysisSession:
    session = AnalysisSession(
        title=payload.title.strip() or "Yeni ihale analizi",
        notes=payload.notes,
    )
    db.add(session)
    db.commit()
    db.refresh(session)
    return session


def list_sessions(db: Session) -> list[AnalysisSession]:
    return list(
        db.scalars(
            select(AnalysisSession)
            .options(selectinload(AnalysisSession.documents))
            .order_by(AnalysisSession.created_at.desc())
        )
    )


def get_session(db: Session, session_id: str) -> AnalysisSession:
    session = db.scalar(
        select(AnalysisSession)
        .options(selectinload(AnalysisSession.documents))
        .where(AnalysisSession.id == session_id)
    )
    if session is None:
        raise SessionNotFoundError(session_id)
    return session


def delete_session(db: Session, session_id: str) -> None:
    session = get_session(db, session_id)
    db.delete(session)
    db.commit()
    delete_collection(session_id)
    delete_session_files(session_id)


def set_consent(db: Session, session_id: str, allow_external_llm: bool) -> AnalysisSession:
    session = get_session(db, session_id)
    session.allow_external_llm = allow_external_llm
    db.commit()
    db.refresh(session)
    return session


def get_document(db: Session, session_id: str, document_id: str) -> Document:
    document = db.scalar(
        select(Document).where(Document.id == document_id, Document.session_id == session_id)
    )
    if document is None:
        raise DocumentNotFoundError(document_id)
    return document


def add_document(
    db: Session,
    session_id: str,
    filename: str,
    data: bytes,
    document_type: DocumentType = "diger",
) -> Document:
    session = get_session(db, session_id)
    settings = get_settings()
    if len(session.documents) >= settings.max_files_per_session:
        raise FileLimitError(settings.max_files_per_session)

    document_id, path = store_pdf(session_id, data)
    try:
        page_count, _ok = inspect_pdf(path, filename)
    except Exception:
        if path.exists():
            path.unlink()
        raise

    document = Document(
        id=document_id,
        session_id=session.id,
        original_filename=filename,
        stored_filename=path.name,
        document_type=document_type,
        status="uploaded",
        page_count=page_count,
        text_extractable=None,
        ocr_page_count=0,
    )
    db.add(document)
    db.commit()
    db.refresh(document)
    return document


def process_session(db: Session, session_id: str) -> ProcessResult:
    session = get_session(db, session_id)
    processed = 0
    failed = 0
    warnings: list[str] = []
    settings = get_settings()

    for document in session.documents:
        pdf_path = settings.uploads_dir / session_id / document.stored_filename
        try:
            pages, page_warnings = extract_pages(pdf_path, document.original_filename)
            save_pages(session_id, document.id, pages)
            document.status = "processed"
            document.page_count = len(pages)
            document.ocr_page_count = sum(
                1 for page in pages if page.extraction_method in {"ocr", "mixed"}
            )
            document.text_extractable = any(page.char_count > 0 for page in pages)
            document.error_message = None
            processed += 1
            warnings.extend(
                f"{document.original_filename}: {item}" for item in page_warnings
            )
        except Exception as exc:
            document.status = "failed"
            document.error_message = str(exc)
            failed += 1
    db.commit()
    session = get_session(db, session_id)
    try:
        index_session(session_id, list(session.documents))
    except Exception:
        warnings.append("Vektör dizini oluşturulamadı; soru-cevap sınırlı çalışabilir.")
    return ProcessResult(
        session_id=session_id,
        processed=processed,
        failed=failed,
        documents=[DocumentRead.model_validate(item) for item in session.documents],
        warnings=warnings,
    )


def document_pages(
    db: Session, session_id: str, document_id: str
) -> tuple[Document, list[PageExtract]]:
    document = get_document(db, session_id, document_id)
    return document, load_pages(session_id, document_id)


def analyze_session(db: Session, session_id: str) -> AnalysisResult:
    session = get_session(db, session_id)
    if any(item.status == "uploaded" for item in session.documents):
        process_session(db, session_id)
        session = get_session(db, session_id)
    if not any(item.status == "processed" for item in session.documents):
        raise AnalysisNotReadyError()
    return run_analysis(db, session_id, list(session.documents), session.allow_external_llm)


def get_analysis(session_id: str) -> AnalysisResult:
    result = load_analysis(session_id)
    if result is None:
        raise AnalysisNotReadyError()
    return result


def analyze_risks_session(db: Session, session_id: str) -> RiskAnalysisResult:
    session = get_session(db, session_id)
    processed_docs = [item for item in session.documents if item.status == "processed"]
    if not processed_docs or any(item.status == "uploaded" for item in session.documents):
        raise AnalysisNotReadyError()
    return run_risk_analysis(
        session_id,
        processed_docs,
        allow_external=session.allow_external_llm,
    )


def get_risks(session_id: str) -> RiskAnalysisResult:
    result = load_risks(session_id)
    if result is None:
        raise AnalysisNotReadyError()
    return result


def build_report_pdf(db: Session, session_id: str, *, include_risks: bool = True) -> bytes:
    session = get_session(db, session_id)
    analysis = load_analysis(session_id)
    if analysis is None:
        raise AnalysisNotReadyError()
    risks = load_risks(session_id) if include_risks else None
    return generate_report_pdf(session, analysis, risks, include_risks=include_risks)
