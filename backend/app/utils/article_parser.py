import re

MADDE_RE = re.compile(
    r"(?i)(?:madde|md\.?)\s*[:.]?\s*(\d+[A-Za-z]?(?:\.\d+)*)",
)
NUMBERED_HEADING_RE = re.compile(
    r"(?m)^\s*(\d+(?:\.\d+){0,3})[\.\)]\s+\S",
)


def article_hints(text: str, limit: int = 12) -> list[str]:
    if not text:
        return []
    found: list[str] = []
    seen: set[str] = set()
    for match in MADDE_RE.finditer(text):
        label = f"Madde {match.group(1)}"
        if label not in seen:
            seen.add(label)
            found.append(label)
    if len(found) < 3:
        for match in NUMBERED_HEADING_RE.finditer(text):
            label = match.group(1)
            if label not in seen:
                seen.add(label)
                found.append(label)
            if len(found) >= limit:
                break
    return found[:limit]
