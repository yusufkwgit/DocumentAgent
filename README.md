# DocumentAgent

Ağrı Belediyesi için ihale dokümanı analiz ve soru-cevap sistemi.

Bu depo aşamalı geliştirilir. **Aşama 6 tamamlandı:** PDF işleme, ChromaDB / yerel dizin, yapılandırılmış çıkarım, kaynaklı soru-cevap, ihale risk analizi/çapraz kontrol, kurumsal PDF rapor üretimi ve Streamlit kullanıcı arayüzü.

Yerel varsayılan LLM: **Ollama**. Ollama yoksa çıkarım kurallı (regex) çalışır; soru-cevap belgeden cümle seçer, uydurmaz. OpenAI/Anthropic yalnızca `.env` + oturum onayı ile.

## Gereksinimler

- Python 3.11+
- (İsteğe bağlı) [Tesseract OCR](https://github.com/tesseract-ocr/tesseract) ve Türkçe dil paketi (`tur`)
- (İsteğe bağlı) [Ollama](https://ollama.com) — `llama3.1` ve `nomic-embed-text`

Windows Tesseract kurulumu sonrası varsayılan yol otomatik aranır (`C:\Program Files\Tesseract-OCR\tesseract.exe`). Farklıysa `.env` içinde `TESSERACT_CMD` verin.

## Kurulum

```powershell
cd C:\Users\yusuf\Desktop\Projeler\DocumentAgent
python -m venv .venv
.\.venv\Scripts\Activate.ps1
pip install -r requirements.txt
copy .env.example .env
```

## API'yi çalıştırma

```powershell
.\.venv\Scripts\Activate.ps1
uvicorn app.main:app --app-dir backend --reload --host 127.0.0.1 --port 8000
```

- Sağlık: http://127.0.0.1:8000/api/v1/health
- OpenAPI: http://127.0.0.1:8000/docs

## Streamlit Kullanıcı Arayüzünü Çalıştırma

API sunucusu çalışırken ikinci bir terminalde aşağıdaki komutu çalıştırın:

```powershell
.\.venv\Scripts\Activate.ps1
streamlit run frontend/app.py
```

- Arayüz: http://127.0.0.1:8501 (Farklı API adresi için `DOCUMENT_AGENT_API_URL` ortam değişkenini ayarlayın.)

## Temel kullanım

1. `POST /api/v1/sessions` — ihale oturumu oluşturun.
2. `POST /api/v1/sessions/{id}/documents` — bir veya daha fazla PDF yükleyin (`document_type`: `idari_sartname`, `teknik_sartname`, `sozlesme_tasarisi`, `diger`).
3. `POST /api/v1/sessions/{id}/process` — metin çıkarma ve vektör dizini.
4. `POST /api/v1/sessions/{id}/analyze` — yapılandırılmış ihale alanları (kaynaklı JSON).
5. `POST /api/v1/sessions/{id}/risks` — 4734/4735 sayılı Kanunlar bağlamında ihale risk analizi ve belgeler arası çapraz kontrol (Ollama + kural tabanlı yedek).
6. `GET /api/v1/sessions/{id}/risks` — kaydedilmiş risk analizi sonucu.
7. `GET /api/v1/sessions/{id}/report.pdf` — ihale künyesi, risk analizi ve incelenen belgeleri içeren kurumsal PDF raporu (`include_risks=true|false`).
8. `POST /api/v1/sessions/{id}/qa` — `{"question": "..."}` kaynaklı cevap. Yoksa: *Yüklenen belgelerde bu sorunun cevabına ulaşılamadı.*
9. `POST /api/v1/sessions/{id}/consent` — bulut LLM onayı (`allow_external_llm`).
10. `DELETE /api/v1/sessions/{id}` — oturum, dosyalar ve vektör koleksiyonu.

Şifreli veya imzasız dosyalar yüklenmez. Tesseract yoksa taranmış sayfalar boş kalabilir; API çökmez, uyarı döner.

## Testler

```powershell
.\.venv\Scripts\Activate.ps1
pytest
```

## Güvenlik notları

- API anahtarlarını yalnızca `.env` dosyasına yazın.
- Loglara belge içeriği ve anahtar yazılmaz.
- Yüklenen dosyalar `data/uploads/{oturum}` altında UUID adıyla saklanır.
- İlk kullanımda yalnızca kamuya açık geçmiş ihale PDF'leri kullanın.

## Klasör yapısı

```
backend/app/     FastAPI uygulaması
frontend/        Streamlit kullanıcı arayüzü ve API istemcisi
tests/           Birim ve API testleri
data/            Yüklemeler ve işlenmiş metin (git'e gitmez)
```
