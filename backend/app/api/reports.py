from fastapi import APIRouter, Depends, Query
from fastapi.responses import Response
from sqlalchemy.orm import Session

from app.api.deps import db_session
from app.services import session_service

router = APIRouter(prefix="/sessions/{session_id}", tags=["reports"])


@router.get("/report.pdf")
def download_report_pdf(
    session_id: str,
    include_risks: bool = Query(default=True),
    db: Session = Depends(db_session),
) -> Response:
    pdf_bytes = session_service.build_report_pdf(
        db,
        session_id,
        include_risks=include_risks,
    )
    filename = f"ihale_raporu_{session_id}.pdf"
    return Response(
        content=pdf_bytes,
        media_type="application/pdf",
        headers={"Content-Disposition": f'attachment; filename="{filename}"'},
    )
