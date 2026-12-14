import re
import unicodedata

_TOKEN_RE = re.compile(r"[0-9a-zA-ZçğıöşüÇĞİÖŞÜ%]+", re.UNICODE)
STOPWORDS = {
    "nedir",
    "ne",
    "mi",
    "mı",
    "mu",
    "mü",
    "nasıl",
    "var",
    "yok",
    "ile",
    "için",
    "bu",
    "bir",
    "ve",
    "veya",
    "kaç",
    "kadar",
    "hangi",
    "midir",
    "mıdır",
}


def normalize(text: str) -> str:
    folded = unicodedata.normalize("NFC", text or "").casefold()
    return re.sub(r"\s+", " ", folded).strip()


def tokens(text: str) -> list[str]:
    return [match.group(0).casefold() for match in _TOKEN_RE.finditer(text or "")]


def content_tokens(text: str) -> list[str]:
    return [token for token in tokens(text) if token not in STOPWORDS and len(token) > 2]
