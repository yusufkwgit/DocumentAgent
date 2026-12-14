from __future__ import annotations

import os
from typing import Any

import streamlit as st

try:
    from frontend.api_client import ApiClientError, DocumentAgentClient
except ModuleNotFoundError:
    from api_client import ApiClientError, DocumentAgentClient

API_BASE_URL = os.getenv("DOCUMENT_AGENT_API_URL", "http://127.0.0.1:8000")

DOC_TYPE_LABELS: dict[str, str] = {
    "idari_sartname": "İdari Şartname",
    "teknik_sartname": "Teknik Şartname",
    "sozlesme_tasarisi": "Sözleşme Tasarısı",
    "diger": "Diğer",
}

FIELD_LABELS: dict[str, str] = {
    "ihale_adi": "İhale Adı",
    "ihale_konusu": "İhale Konusu",
    "ikn": "İhale Kayıt No (İKN)",
    "ihale_usulu": "İhale Usulü",
    "idare_adi": "İdare Adı",
    "ihale_tarihi": "İhale Tarihi",
    "son_teklif_tarihi": "Son Teklif / Başvuru Tarihi",
    "isin_suresi": "İşin Süresi",
    "isin_yeri": "İşin Yapılacağı Yer",
    "gecici_teminat": "Geçici Teminat",
    "kesin_teminat": "Kesin Teminat",
    "is_deneyim_belgesi": "İş Deneyim Belgesi",
    "benzer_is": "Benzer İş",
    "ekonomik_mali_yeterlik": "Ekonomik ve Mali Yeterlik",
    "mesleki_teknik_yeterlik": "Mesleki ve Teknik Yeterlik",
    "istenen_belgeler": "İstenen Belgeler",
    "sozlesme_suresi": "Sözleşme Süresi",
    "gecikme_cezalari": "Gecikme Cezaları",
    "diger_yukumlulukler": "Diğer Yükümlülükler",
}

SEVERITY_META: dict[str, tuple[str, str, str]] = {
    "yuksek": ("🔴 Yüksek", "#B91C1C", "#FEE2E2"),
    "orta": ("🟠 Orta", "#B45309", "#FEF3C7"),
    "dusuk": ("🔵 Düşük", "#1D4ED8", "#DBEAFE"),
}

CATEGORY_LABELS: dict[str, str] = {
    "mali": "Mali",
    "hukuki": "Hukuki",
    "teknik": "Teknik",
    "takvim": "Takvim",
    "belge_celiskisi": "Belge Çelişkisi",
}


def _get_client() -> DocumentAgentClient:
    return DocumentAgentClient(base_url=API_BASE_URL)


def _badge_html(label: str, text_color: str, bg_color: str) -> str:
    return (
        f"<span style='display:inline-block;padding:2px 8px;border-radius:999px;"
        f"font-size:0.8rem;font-weight:600;color:{text_color};background:{bg_color};'>"
        f"{label}</span>"
    )


def _find_excerpt(
    client: DocumentAgentClient,
    session_id: str,
    documents: list[dict[str, Any]],
    source_file: str | None,
    page_number: int | None,
    value: str | None,
) -> str:
    if not (source_file and page_number):
        return "-"
    doc_match = next(
        (d for d in documents if d.get("original_filename") == source_file),
        None,
    )
    if not doc_match:
        return value or "-"
    cache: dict[str, list[dict[str, Any]]] = st.session_state.setdefault("page_cache", {})
    doc_id = doc_match["id"]
    if doc_id not in cache:
        try:
            payload = client.get_document_pages(session_id, doc_id)
            cache[doc_id] = payload.get("pages", [])
        except ApiClientError:
            cache[doc_id] = []
    page_obj = next(
        (p for p in cache[doc_id] if p.get("page_number") == page_number),
        None,
    )
    if not page_obj or not page_obj.get("text"):
        return value or "-"
    lines = [line.strip() for line in page_obj["text"].splitlines() if line.strip()]
    if value:
        needle = value.casefold()[:40]
        for line in lines:
            if needle in line.casefold():
                return line[:280]
    return lines[0][:280] if lines else (value or "-")


def _render_sidebar(client: DocumentAgentClient) -> tuple[bool, dict[str, Any] | None]:
    st.sidebar.markdown("## 🏛️ Ağrı Belediyesi")
    st.sidebar.caption("İhale Doküman Analiz ve Risk Sistemi")
    st.sidebar.divider()

    st.sidebar.subheader("Sistem Durumu")
    api_online = False
    try:
        health = client.health()
        api_online = True
        st.sidebar.markdown(
            _badge_html("API: Çevrimiçi", "#166534", "#DCFCE7"),
            unsafe_allow_html=True,
        )
        llm_provider = str(health.get("llm_provider", "ollama")).capitalize()
        llm_bg = "#DCFCE7" if llm_provider.lower() == "ollama" else "#FEF3C7"
        llm_fg = "#166534" if llm_provider.lower() == "ollama" else "#92400E"
        st.sidebar.markdown(
            _badge_html(f"LLM: {llm_provider}", llm_fg, llm_bg),
            unsafe_allow_html=True,
        )
        if health.get("ocr_available"):
            st.sidebar.markdown(
                _badge_html("Tesseract OCR: Hazır", "#166534", "#DCFCE7"),
                unsafe_allow_html=True,
            )
        else:
            st.sidebar.markdown(
                _badge_html("Tesseract OCR: Pasif", "#92400E", "#FEF3C7"),
                unsafe_allow_html=True,
            )
    except ApiClientError as exc:
        st.sidebar.markdown(
            _badge_html("API: Çevrimdışı", "#991B1B", "#FEE2E2"),
            unsafe_allow_html=True,
        )
        st.sidebar.warning(exc.message)
        st.sidebar.code(
            ".\\.venv\\Scripts\\uvicorn.exe app.main:app --app-dir backend --reload --host 127.0.0.1 --port 8000",
            language="powershell",
        )
        return False, None

    st.sidebar.divider()
    st.sidebar.subheader("İhale Oturumları")

    with st.sidebar.form("new_session_form", clear_on_submit=True):
        new_title = st.text_input(
            "Yeni Oturum Başlığı",
            placeholder="Örn. Yol Bakım İhalesi",
        )
        new_notes = st.text_area("Not (isteğe bağlı)", height=68)
        submitted = st.form_submit_button("Yeni Oturum Oluştur", use_container_width=True)
        if submitted:
            title_clean = new_title.strip() or "Yeni ihale analizi"
            try:
                created = client.create_session(
                    title=title_clean,
                    notes=new_notes.strip() or None,
                )
                st.session_state["selected_session_id"] = created["id"]
                st.rerun()
            except ApiClientError as exc:
                st.sidebar.error(exc.message)

    try:
        sessions = client.list_sessions()
    except ApiClientError as exc:
        st.sidebar.error(exc.message)
        return api_online, None

    if not sessions:
        st.sidebar.info("Henüz ihale oturumu yok. Yukarıdan yeni bir oturum oluşturun.")
        return api_online, None

    session_map = {item["id"]: item for item in sessions}
    session_ids = list(session_map.keys())
    current_id = st.session_state.get("selected_session_id")
    default_idx = session_ids.index(current_id) if current_id in session_map else 0

    selected_id = st.sidebar.selectbox(
        "Mevcut Oturum Seçin",
        options=session_ids,
        index=default_idx,
        format_func=lambda sid: (
            f"{session_map[sid]['title']} ({session_map[sid]['document_count']} belge)"
        ),
    )
    st.session_state["selected_session_id"] = selected_id
    selected_session = session_map[selected_id]

    if st.sidebar.button("Seçili Oturumu Sil", type="secondary", use_container_width=True):
        try:
            client.delete_session(selected_id)
            st.session_state.pop("selected_session_id", None)
            st.session_state.get("qa_history", {}).pop(selected_id, None)
            st.rerun()
        except ApiClientError as exc:
            st.sidebar.error(exc.message)

    st.sidebar.divider()
    st.sidebar.subheader("Gizlilik / Bulut LLM Onayı")
    current_consent = bool(selected_session.get("allow_external_llm", False))
    new_consent = st.sidebar.toggle(
        "Bulut LLM kullanımına izin ver",
        value=current_consent,
        key=f"consent_toggle_{selected_id}",
        help="Varsayılan olarak kapalıdır (Yerel Mod). Açıldığında yalnızca sistem ayarı da izin veriyorsa bulut LLM kullanılabilir.",
    )
    if new_consent != current_consent:
        try:
            client.update_consent(selected_id, new_consent)
            st.rerun()
        except ApiClientError as exc:
            st.sidebar.error(exc.message)
    if new_consent:
        st.sidebar.caption("Durum: Oturum onayı açık (sistem ayarı gerekir).")
    else:
        st.sidebar.caption("Durum: Yerel Mod (belge verileri dışarı gönderilmez).")

    return api_online, selected_session


def _render_documents_tab(
    client: DocumentAgentClient,
    session_id: str,
    documents: list[dict[str, Any]],
) -> None:
    st.subheader("PDF Belge Yükleme ve İşleme")
    col_u1, col_u2 = st.columns([2, 1])
    with col_u1:
        uploaded_files = st.file_uploader(
            "İhale PDF Belgelerini Seçin",
            type=["pdf"],
            accept_multiple_files=True,
            key=f"uploader_{session_id}",
        )
    with col_u2:
        doc_type = st.selectbox(
            "Belge Türü",
            options=list(DOC_TYPE_LABELS.keys()),
            format_func=lambda key: DOC_TYPE_LABELS[key],
            key=f"doctype_{session_id}",
        )
        upload_and_process = st.button(
            "Belgeleri Yükle ve İşle",
            type="primary",
            use_container_width=True,
            disabled=not uploaded_files,
        )

    if upload_and_process and uploaded_files:
        payload_files = [(file.name, file.getvalue()) for file in uploaded_files]
        try:
            with st.spinner("PDF dosyaları yükleniyor ve metin çıkarılıyor..."):
                client.upload_documents(session_id, payload_files, document_type=doc_type)
                proc = client.process_documents(session_id)
            st.session_state.pop("page_cache", None)
            st.success(
                f"{proc['processed']} belge başarıyla işlendi"
                + (f", {proc['failed']} belge hatalı." if proc["failed"] else ".")
            )
            for warn in proc.get("warnings", []):
                st.warning(warn)
            st.rerun()
        except ApiClientError as exc:
            st.error(exc.message)

    st.divider()
    st.subheader("Yüklü Belgeler")
    if not documents:
        st.info("Bu oturuma henüz PDF yüklenmemiş.")
        return

    rows = [
        {
            "Dosya Adı": doc.get("original_filename"),
            "Belge Türü": DOC_TYPE_LABELS.get(doc.get("document_type", ""), doc.get("document_type")),
            "Durum": doc.get("status"),
            "Sayfa": doc.get("page_count") if doc.get("page_count") is not None else "-",
            "OCR Sayfa": doc.get("ocr_page_count", 0),
            "Hata": doc.get("error_message") or "-",
        }
        for doc in documents
    ]
    st.dataframe(rows, use_container_width=True, hide_index=True)


def _render_analysis_tab(
    client: DocumentAgentClient,
    session_id: str,
    documents: list[dict[str, Any]],
    analysis: dict[str, Any] | None,
) -> None:
    st.subheader("İhale Künyesi ve Yapılandırılmış Çıkarım")
    if analysis is None:
        st.info("Henüz yapılandırılmış analiz yapılmadı. Üst çubuktan 'Analiz Et' butonuna basın.")
        return

    engine = (
        f"LLM ({analysis.get('llm_provider')})"
        if analysis.get("llm_used") and analysis.get("llm_provider")
        else "Kural Tabanlı (Regex)"
    )
    st.caption(f"Analiz Motoru: **{engine}** | İndekslenen Parça: **{analysis.get('chunk_count', 0)}**")
    for warn in analysis.get("warnings", []):
        st.warning(warn)

    fields = analysis.get("fields", [])
    found_fields = [f for f in fields if f.get("value")]
    missing_fields = [f for f in fields if not f.get("value")]

    if found_fields:
        rows = []
        for field in found_fields:
            label = FIELD_LABELS.get(field["field"], field["field"])
            page_info = f"Sayfa {field['page_number']}" if field.get("page_number") else "-"
            if field.get("article"):
                page_info = f"{page_info} ({field['article']})"
            excerpt = _find_excerpt(
                client,
                session_id,
                documents,
                field.get("source_file"),
                field.get("page_number"),
                field.get("value"),
            )
            rows.append(
                {
                    "Alan": label,
                    "Tespit Edilen Değer": field["value"],
                    "Kaynak Belge": field.get("source_file") or "-",
                    "Sayfa / Madde": page_info,
                    "Alıntı": excerpt,
                }
            )
        st.dataframe(rows, use_container_width=True, hide_index=True)
    else:
        st.warning("Belgelerden yapılandırılmış ihale alanı çıkarılamadı.")

    if missing_fields:
        with st.expander(f"Belgede Bulunamayan Alanlar ({len(missing_fields)})"):
            for item in missing_fields:
                st.write(f"- **{FIELD_LABELS.get(item['field'], item['field'])}:** {item.get('note') or 'Belgede bulunamadı'}")


def _render_risks_tab(risks: dict[str, Any] | None) -> None:
    st.subheader("İhale Risk Analizi ve Çapraz Kontrol")
    if risks is None:
        st.info("Henüz risk analizi çalıştırılmadı. Üst çubuktan 'Risk Analizi Çalıştır' butonuna basın.")
        return

    c1, c2, c3 = st.columns(3)
    c1.metric("Yüksek Risk", risks.get("high_count", 0))
    c2.metric("Orta Risk", risks.get("medium_count", 0))
    c3.metric("Düşük Risk", risks.get("low_count", 0))

    st.info(risks.get("summary", ""))
    for warn in risks.get("warnings", []):
        st.warning(warn)

    items = risks.get("risks", [])
    if not items:
        st.success("İncelenen belgelerde kritik bir risk veya çelişki tespit edilmedi.")
        return

    filter_choice = st.selectbox(
        "Önem Derecesine Göre Filtrele",
        options=["tumu", "yuksek", "orta", "dusuk"],
        format_func=lambda k: {
            "tumu": "Tümü",
            "yuksek": "Yüksek",
            "orta": "Orta",
            "dusuk": "Düşük",
        }[k],
    )
    filtered = [
        item for item in items if filter_choice == "tumu" or item.get("severity") == filter_choice
    ]

    for item in filtered:
        sev = item.get("severity", "orta")
        sev_label, sev_fg, sev_bg = SEVERITY_META.get(sev, ("Orta", "#B45309", "#FEF3C7"))
        cat_label = CATEGORY_LABELS.get(item.get("category", ""), item.get("category", ""))
        header = f"{sev_label} | [{item.get('code')}] {item.get('title')} ({cat_label})"
        with st.expander(header, expanded=(sev == "yuksek")):
            st.markdown(
                _badge_html(sev_label, sev_fg, sev_bg)
                + " "
                + _badge_html(f"Kategori: {cat_label}", "#334155", "#F1F5F9"),
                unsafe_allow_html=True,
            )
            st.markdown(f"**Açıklama:** {item.get('description', '')}")
            st.markdown(f"**Öneri:** {item.get('recommendation', '')}")
            sources = item.get("sources", [])
            if sources:
                st.markdown("**Kaynaklar:**")
                for src in sources:
                    dtype = DOC_TYPE_LABELS.get(src.get("document_type", ""), src.get("document_type", ""))
                    st.markdown(
                        f"- **{src.get('document_name')}** ({dtype}, Sayfa {src.get('page')}): "
                        f"\"{src.get('quote')}\""
                    )
            else:
                st.caption("Kaynak: İncelenen belgelerde ilgili ifade bulunamadı.")


def _render_qa_tab(client: DocumentAgentClient, session_id: str) -> None:
    st.subheader("Belgeye Sor (Kaynaklı Soru-Cevap)")
    history_store: dict[str, list[dict[str, Any]]] = st.session_state.setdefault("qa_history", {})
    messages = history_store.setdefault(session_id, [])

    for msg in messages:
        with st.chat_message(msg["role"]):
            st.write(msg["content"])
            for cit in msg.get("citations", []):
                with st.container(border=True):
                    art = f" | {cit['article']}" if cit.get("article") else ""
                    st.caption(f"📄 {cit['source_file']} — Sayfa {cit['page_number']}{art}")
                    st.write(cit["excerpt"])

    question = st.chat_input(
        "İhale dokümanları hakkında soru sorun (ör. Geçici teminat oranı nedir?)"
    )
    if question:
        messages.append({"role": "user", "content": question, "citations": []})
        with st.chat_message("user"):
            st.write(question)

        with st.chat_message("assistant"):
            try:
                with st.spinner("Belgeler taranıyor..."):
                    resp = client.ask_question(session_id, question)
                answer = resp.get("answer", "")
                citations = resp.get("citations", [])
                st.write(answer)
                for cit in citations:
                    with st.container(border=True):
                        art = f" | {cit['article']}" if cit.get("article") else ""
                        st.caption(f"📄 {cit['source_file']} — Sayfa {cit['page_number']}{art}")
                        st.write(cit["excerpt"])
                messages.append(
                    {"role": "assistant", "content": answer, "citations": citations}
                )
            except ApiClientError as exc:
                st.error(exc.message)
                messages.append(
                    {"role": "assistant", "content": exc.message, "citations": []}
                )


def main() -> None:
    st.set_page_config(
        page_title="Ağrı Belediyesi - İhale Doküman Asistanı",
        page_icon="🏛️",
        layout="wide",
    )

    client = _get_client()
    try:
        api_online, session = _render_sidebar(client)
        if not api_online:
            st.title("🏛️ Ağrı Belediyesi İhale Doküman Analiz Sistemi")
            st.error(
                "Arka uç API sunucusuna ulaşılamadı. Sol paneldeki komutla sunucuyu başlattıktan sonra sayfayı yenileyin."
            )
            return

        if session is None:
            st.title("🏛️ Ağrı Belediyesi İhale Doküman Analiz Sistemi")
            st.info("Başlamak için sol menüden yeni bir ihale oturumu oluşturun veya mevcut bir oturumu seçin.")
            return

        session_id = session["id"]

        # Load current session state safely
        try:
            documents = client.list_documents(session_id)
        except ApiClientError:
            documents = []

        analysis: dict[str, Any] | None = None
        try:
            analysis = client.get_analysis(session_id)
        except ApiClientError:
            analysis = None

        risks: dict[str, Any] | None = None
        try:
            risks = client.get_risks(session_id)
        except ApiClientError:
            risks = None

        # Top Action Bar
        st.title(f"📁 {session['title']}")
        st.caption(f"Oturum ID: `{session_id}` | Yüklü Belge: **{len(documents)}**")

        b1, b2, b3, b4 = st.columns(4)
        with b1:
            if st.button("Belgeleri İşle", use_container_width=True, disabled=not documents):
                try:
                    with st.spinner("Belgeler işleniyor..."):
                        proc = client.process_documents(session_id)
                    st.session_state.pop("page_cache", None)
                    st.success(f"{proc['processed']} belge işlendi.")
                    st.rerun()
                except ApiClientError as exc:
                    st.error(exc.message)

        with b2:
            if st.button("Analiz Et", type="primary", use_container_width=True, disabled=not documents):
                try:
                    with st.spinner("İhale alanları çıkarılıyor..."):
                        client.analyze_session(session_id)
                    st.success("Yapılandırılmış ihale analizi tamamlandı.")
                    st.rerun()
                except ApiClientError as exc:
                    st.error(exc.message)

        with b3:
            if st.button("Risk Analizi Çalıştır", use_container_width=True, disabled=not documents):
                try:
                    with st.spinner("4734 / 4735 risk analizi çalıştırılıyor..."):
                        client.analyze_risks(session_id)
                    st.success("Risk analizi tamamlandı.")
                    st.rerun()
                except ApiClientError as exc:
                    st.error(exc.message)

        with b4:
            if analysis is not None:
                try:
                    pdf_bytes = client.download_report_pdf(session_id, include_risks=True)
                    st.download_button(
                        "PDF Raporu İndir",
                        data=pdf_bytes,
                        file_name=f"ihale_raporu_{session_id}.pdf",
                        mime="application/pdf",
                        use_container_width=True,
                    )
                except ApiClientError as exc:
                    st.error(exc.message)
            else:
                st.button(
                    "PDF Raporu İndir",
                    disabled=True,
                    use_container_width=True,
                    help="PDF rapor indirmek için önce 'Analiz Et' adımını tamamlayın.",
                )

        tab_docs, tab_analysis, tab_risks, tab_qa = st.tabs(
            [
                "📄 Belgeler & Yükleme",
                "📋 İhale Özeti & Çıkarım",
                "⚠️ Risk Analizi",
                "💬 Belgeye Sor (Q&A)",
            ]
        )
        with tab_docs:
            _render_documents_tab(client, session_id, documents)
        with tab_analysis:
            _render_analysis_tab(client, session_id, documents, analysis)
        with tab_risks:
            _render_risks_tab(risks)
        with tab_qa:
            _render_qa_tab(client, session_id)
    finally:
        client.close()


if __name__ == "__main__":
    main()
