from __future__ import annotations

import re

from app.agents.prompts import NOT_FOUND_ANSWER, SYSTEM_GUARD, qa_user_prompt
from app.core.config import get_settings
from app.core.exceptions import AnalysisNotReadyError
from app.schemas.chunk import RetrievedChunk
from app.schemas.qa import Citation, QaResponse
from app.services.llm_service import llm_client
from app.services.vector_store import load_chunks, retrieve
from app.utils.text_norm import content_tokens, normalize, tokens


def _citations(chunks: list[RetrievedChunk], limit: int = 4) -> list[Citation]:
    seen: set[tuple[str, int]] = set()
    items: list[Citation] = []
    for chunk in chunks:
        key = (chunk.source_file, chunk.page_number)
        if key in seen:
            continue
        seen.add(key)
        excerpt = re.sub(r"\s+", " ", chunk.text).strip()[:400]
        items.append(
            Citation(
                source_file=chunk.source_file,
                page_number=chunk.page_number,
                article=chunk.article,
                excerpt=excerpt,
            )
        )
        if len(items) >= limit:
            break
    return items


def _answer_grounded(answer: str, chunks: list[RetrievedChunk]) -> bool:
    if NOT_FOUND_ANSWER in answer:
        return False
    compact = normalize(answer)
    if len(compact) < 8:
        return False
    blob = normalize(" ".join(chunk.text for chunk in chunks))
    words = [word for word in tokens(answer) if len(word) > 3]
    if not words:
        return compact in blob
    hits = sum(1 for word in set(words) if word in blob)
    return hits / max(len(set(words)), 1) >= 0.35


def _extractive(question: str, chunks: list[RetrievedChunk]) -> str:
    q_tokens = set(content_tokens(question))
    distinctive = {token for token in q_tokens if len(token) > 4}
    sentences: list[str] = []
    for chunk in chunks[:4]:
        for piece in re.split(r"(?<=[\.\!\?])\s+", chunk.text):
            piece = piece.strip()
            if not piece:
                continue
            piece_tokens = set(content_tokens(piece))
            overlap = q_tokens & piece_tokens
            if distinctive:
                needed = min(2, len(distinctive))
                if len(distinctive & piece_tokens) < needed:
                    continue
            if len(overlap) >= 1:
                sentences.append(piece)
    if not sentences:
        return NOT_FOUND_ANSWER
    return " ".join(sentences[:4])


def answer_question(session_id: str, question: str, *, allow_external: bool) -> QaResponse:
    if not load_chunks(session_id):
        raise AnalysisNotReadyError()
    settings = get_settings()
    chunks = retrieve(session_id, question, settings.retrieve_k)
    strong = [item for item in chunks if item.score >= 0.12]
    if not strong:
        return QaResponse(
            answer=NOT_FOUND_ANSWER,
            found=False,
            citations=[],
            provider="none",
            question=question,
        )

    llm_answer = None
    provider = "extractive"
    try:
        result = llm_client.generate(
            SYSTEM_GUARD,
            qa_user_prompt(question, strong),
            allow_external=allow_external,
        )
        if result:
            llm_answer = result.text
            provider = result.provider
    except Exception:
        llm_answer = None

    if llm_answer and _answer_grounded(llm_answer, strong):
        answer = llm_answer
        found = NOT_FOUND_ANSWER not in answer
    else:
        answer = _extractive(question, strong)
        provider = "extractive"
        found = answer != NOT_FOUND_ANSWER
        if not found:
            return QaResponse(
                answer=NOT_FOUND_ANSWER,
                found=False,
                citations=[],
                provider=provider,
                question=question,
            )

    if not found:
        return QaResponse(
            answer=NOT_FOUND_ANSWER,
            found=False,
            citations=[],
            provider=provider,
            question=question,
        )

    return QaResponse(
        answer=answer,
        found=True,
        citations=_citations(strong),
        provider=provider,
        question=question,
    )
