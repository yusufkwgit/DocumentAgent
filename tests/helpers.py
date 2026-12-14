import pymupdf


def make_pdf_bytes(text: str, pages: int = 1) -> bytes:
    document = pymupdf.open()
    for index in range(pages):
        page = document.new_page()
        y = 56
        lines = [line for line in text.splitlines() if line.strip()]
        lines.append(f"Sayfa {index + 1}")
        for line in lines:
            page.insert_text((72, y), line.strip())
            y += 14
            if y > 800:
                break
    data = document.tobytes()
    document.close()
    return data


def make_encrypted_pdf_bytes() -> bytes:
    document = pymupdf.open()
    page = document.new_page()
    page.insert_text((72, 72), "gizli")
    data = document.tobytes(
        encryption=pymupdf.PDF_ENCRYPT_AES_256,
        user_pw="test-sifre",
        owner_pw="owner-sifre",
    )
    document.close()
    return data
