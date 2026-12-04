"""FR-02: mask personal numbers before any text reaches an AI model."""
import re

CARD = re.compile(r"\b(?:\d[ -]?){12,15}(\d{4})\b")
PHONE = re.compile(r"(?<!\d)(?:\+?91[ -]?)?[6-9]\d{9}(?!\d)")
UPI_ID = re.compile(r"\b[\w.\-]{2,}@[a-zA-Z]{2,}\b")


def mask(text: str) -> str:
    text = CARD.sub(lambda m: "XXXX XXXX XXXX " + m.group(1), text)
    text = PHONE.sub("[phone removed]", text)
    text = UPI_ID.sub("[UPI ID removed]", text)
    return text


def has_unmasked_pii(text: str) -> bool:
    """Used by the Day 5 tests: true if a full card number, phone or UPI ID remains."""
    if re.search(r"\b(?:\d[ -]?){12,15}\d{4}\b", text.replace("XXXX XXXX XXXX", "")):
        return True
    return bool(PHONE.search(text) or UPI_ID.search(text))
