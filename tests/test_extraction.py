from app.models.document import Document
from app.schemas.chunk import DocumentChunk
from app.services.chunking_service import chunks_from_pages
from app.services.extraction_service import _merge_llm, heuristic_extract
from app.schemas.document import PageExtract


def _chunks(text: str) -> list[DocumentChunk]:
    document = Document(
        id="doc-1",
        session_id="s-1",
        original_filename="idari.pdf",
        stored_filename="doc-1.pdf",
        document_type="idari_sartname",
        status="processed",
    )
    pages = [PageExtract(page_number=1, text=text, extraction_method="native", char_count=len(text))]
    return chunks_from_pages("s-1", document, pages)


SAMPLE = """
İhale adı: Ağrı Belediyesi Yol Onarım İşi
İdare: Ağrı Belediyesi
İKN: 2024/123456
İhale usulü: Açık ihale usulü
Madde 10 Geçici teminat oranı %3'tür.
Madde 12 Son teklif tarihi 20.01.2025 saat 14:00.
İşin süresi: 120 gün
İş deneyim belgesi istenmektedir.
Benzer iş: asfalt kaplama ve yol yapım işleri.
Gecikme cezası günlük sözleşme bedelinin binde biri olarak uygulanır.
"""


def test_heuristic_extracts_known_fields():
    fields = {item.field: item for item in heuristic_extract(_chunks(SAMPLE))}
    assert fields["ikn"].value == "2024/123456"
    assert fields["ikn"].page_number == 1
    assert fields["idare_adi"].value == "Ağrı Belediyesi"
    assert "%3" in (fields["gecici_teminat"].value or "")
    assert "20.01.2025" in (fields["son_teklif_tarihi"].value or "")
    assert fields["sozlesme_suresi"].value is None
    assert fields["sozlesme_suresi"].note == "Belgede bulunamadı"


def test_llm_values_without_source_are_dropped():
    chunks = _chunks(SAMPLE)
    seeded = heuristic_extract(chunks)
    merged = _merge_llm(
        seeded,
        '{"fields":[{"field":"ihale_adi","value":"Hayali ihale 999","confidence":0.9}]}',
        chunks,
    )
    by_name = {item.field: item for item in merged}
    assert by_name["ihale_adi"].value != "Hayali ihale 999"
