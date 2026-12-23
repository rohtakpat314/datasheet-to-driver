"""Check every quote in an IR against the PDF's own text (PDR subsystem 5, TR-1).

PDF text extraction mangles spacing and symbols, especially in tables, so
matching compares only letters and digits. Statuses:
    exact      found on the page the model named
    moved      found, but on a different page (source.page is corrected)
    partial    most of the quote's words appear together on one page
    missing    not found: the value needs human review
"""

from __future__ import annotations

import re
import unicodedata
from dataclasses import dataclass

from .ir import RegisterMap, Source
from .pdf_pages import Page

PARTIAL_THRESHOLD = 0.8


def squash(text: str) -> str:
    text = unicodedata.normalize("NFKC", text).lower()
    return re.sub(r"[^0-9a-z]", "", text)


def words(text: str) -> list[str]:
    text = unicodedata.normalize("NFKC", text).lower()
    return re.findall(r"[0-9a-z]+", text)


@dataclass
class QuoteCheck:
    path: str
    quote: str
    claimed_page: int | None
    found_page: int | None
    status: str


def _locate(quote: str, claimed: int | None, pages: list[Page], squashed: dict[int, str]) -> tuple[str, int | None]:
    q = squash(quote)
    if len(q) < 4:
        return "missing", None
    if claimed in squashed and q in squashed[claimed]:
        return "exact", claimed
    for n, text in squashed.items():
        if q in text:
            return "moved", n
    qwords = set(words(quote))
    if not qwords:
        return "missing", None
    best_n, best = None, 0.0
    for p in pages:
        cover = len(qwords & set(words(p.text))) / len(qwords)
        if cover > best:
            best_n, best = p.number, cover
    if best >= PARTIAL_THRESHOLD:
        return "partial", best_n
    return "missing", None


def verify_sources(ir: RegisterMap, pages: list[Page]) -> list[QuoteCheck]:
    """Check every source quote; corrects source.page in place when found."""
    squashed = {p.number: squash(p.text) for p in pages}
    checks: list[QuoteCheck] = []

    def check(path: str, src: Source) -> None:
        status, found = _locate(src.quote, src.page, pages, squashed)
        checks.append(QuoteCheck(path, src.quote, src.page, found, status))
        if found is not None:
            src.page = found

    check("bus", ir.bus.source)
    for reg in ir.registers:
        check(f"{reg.name}", reg.source)
        for f in reg.fields:
            check(f"{reg.name}.{f.name}", f.source)
    return checks


def summarize(checks: list[QuoteCheck]) -> dict[str, int]:
    out = {"exact": 0, "moved": 0, "partial": 0, "missing": 0}
    for c in checks:
        out[c.status] += 1
    return out
