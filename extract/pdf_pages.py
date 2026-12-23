"""Find the datasheet pages worth sending to the model, and cut them out.

Sending only register-map and interface pages keeps cost down and reduces the
chance of mixing up unrelated tables (PDR subsystem 1).
"""

from __future__ import annotations

import io
import re
from dataclasses import dataclass
from pathlib import Path

from pypdf import PdfReader, PdfWriter

KEYWORDS = {
    "register map": 6, "memory map": 6, "register description": 5, "register definitions": 5,
    "reset value": 4, "reset state": 4, "bit": 1, "read/write": 2, "r/w": 2,
    "slave address": 4, "device address": 4, "i2c address": 4, "spi": 1, "i²c": 1, "i2c": 1,
    "cpol": 3, "cpha": 3, "clock polarity": 3, "multibyte": 3, "multiple-byte": 3,
    # Bus timing tables give the maximum clock rates
    "timing": 3, "spi clock": 4, "clock frequency": 4, "clock input frequency": 2,
    "serial clock": 3, "min typ max": 2, "sclk": 1, "f_spi": 3, "fsclk": 3, "f sclk": 3,
}
HEX_ADDR = re.compile(r"\b0x[0-9A-Fa-f]{2}\b|\b[0-9A-F]{2}h\b")
# Register description headings and field tables, e.g. "Register 0xF4", "osrs_t[2:0]", "Bit 7, 6, 5"
REG_HEADING = re.compile(r"register\s+0x[0-9a-f]{2}", re.IGNORECASE)
# Vendor-style headings: "CTRL_REG1 (20h)", "IODIR (0x00)", "TEMP_RESULT (00h)"
NAMED_REG_HEADING = re.compile(r"\b[A-Z][A-Z0-9_]{2,}\s*\((?:0x)?[0-9A-Fa-f]{2}h?\)")
# Pages that never hold register content
SKIP_HEADINGS = ("package information", "packing information", "tape and reel", "revision history",
                 "important notice", "ordering information", "mechanical data", "land pattern",
                 "packaging information", "layout recommendation")
FULL_DOC_PAGES = 60
BIT_RANGE = re.compile(r"\w\[\d+:\d+\]|\bbits?\s+\d+\s*[,:-]", re.IGNORECASE)


@dataclass
class Page:
    number: int  # 1-based, as printed in a PDF viewer
    text: str
    score: float = 0.0


def load_pages(pdf: Path) -> list[Page]:
    reader = PdfReader(str(pdf))
    return [Page(i + 1, page.extract_text() or "") for i, page in enumerate(reader.pages)]


def score_page(text: str) -> float:
    low = text.lower()
    score = sum(weight * low.count(word) for word, weight in KEYWORDS.items())
    score += 0.5 * len(HEX_ADDR.findall(text))
    score += 3 * len(REG_HEADING.findall(text))
    score += 1 * len(BIT_RANGE.findall(text))
    score += 3 * len(NAMED_REG_HEADING.findall(text))
    return score


def is_skippable(text: str) -> bool:
    """A page about packaging, ordering or legal text, with no register content."""
    head = " ".join(text.split())[:400].lower()
    return any(h in head for h in SKIP_HEADINGS) and not HEX_ADDR.search(text)


def candidate_pages(pages: list[Page], max_pages: int = 30, min_score: float = 8.0,
                    full_doc_pages: int = FULL_DOC_PAGES) -> list[int]:
    """Page numbers to send, in order.

    Datasheets up to `full_doc_pages` long are sent whole, minus packaging,
    ordering and legal pages: keyword scoring misses vendor-specific register
    headings (it skipped every LIS3DH register description), and a missed page
    costs far more than the tokens saved. Longer datasheets send high-scoring
    pages plus one neighbour each side, since register tables often continue
    onto the next page.
    """
    for p in pages:
        p.score = score_page(p.text)
    if len(pages) <= full_doc_pages:
        return [p.number for p in pages if not is_skippable(p.text)]
    ranked = sorted((p for p in pages if p.score >= min_score), key=lambda p: -p.score)
    chosen: set[int] = set()
    for p in ranked:
        if len(chosen) >= max_pages:
            break
        for n in (p.number - 1, p.number, p.number + 1):
            if 1 <= n <= len(pages) and len(chosen) < max_pages:
                chosen.add(n)
    # Register descriptions run across consecutive pages: fill one-page gaps.
    for n in sorted(chosen):
        if n + 2 in chosen and n + 1 not in chosen and len(chosen) < max_pages:
            chosen.add(n + 1)
    return sorted(chosen)


def subset_pdf(pdf: Path, page_numbers: list[int]) -> bytes:
    reader = PdfReader(str(pdf))
    writer = PdfWriter()
    for n in page_numbers:
        writer.add_page(reader.pages[n - 1])
    buf = io.BytesIO()
    writer.write(buf)
    return buf.getvalue()
