"""Interactive HTML report: every extracted register, its datasheet quote, and
anything that needs a human to check it.

The page is d2d/report_app.html, a single self-contained file (no network, no
dependencies). This module gathers each chip's register map, quote checks,
rule problems, reference score, Claude's datasheet notes and the driver's
register values, and embeds them as JSON in a copy of that file.

build/report/index.html shows every chip; build/report/<chip>.html is the same
page opened on that chip.
"""

from __future__ import annotations

import json
import os
import re
from collections import defaultdict
from pathlib import Path

TEMPLATE = Path(__file__).with_name("report_app.html")
DATA_OPEN = '<script id="d2d-data" type="application/json">'


def _rel(path: Path, out: Path) -> str:
    return os.path.relpath(path, out).replace(os.sep, "/")


def _hex(a: str) -> int:
    return int(str(a), 16)


def _bus_summary(bus: dict) -> str:
    parts = []
    if bus.get("i2c_addresses"):
        parts.append(f"I2C {', '.join(bus['i2c_addresses'])}"
                     + (f" up to {bus['i2c_max_hz'] / 1e3:g} kHz" if bus.get("i2c_max_hz") else ""))
    if bus.get("spi_modes"):
        parts.append(f"SPI mode {', '.join(map(str, bus['spi_modes']))}"
                     + (f" up to {bus['spi_max_hz'] / 1e6:g} MHz" if bus.get("spi_max_hz") else ""))
    return " \u00b7 ".join(parts) or "/".join(bus.get("protocols", [])).upper()


def _quote(src: dict, check: dict | None) -> dict:
    out = {"page": src.get("page"), "quote": src.get("quote"), "status": None}
    if check:
        out["status"] = check["status"]
        if check.get("found_page") and check["found_page"] != src.get("page"):
            out["found_page"] = check["found_page"]
    return out


def _quote_issues(q: dict) -> list[dict]:
    p = q.get("page")
    if q["status"] == "missing":
        return [{"kind": "quote-missing", "text": "This quote wasn't found in the PDF text, so the value is unverified. "
                                                   f"Open page {p} and compare it by hand."}]
    if q["status"] == "partial":
        return [{"kind": "quote-partial", "text": "Only some of this quote's words were found together in the PDF text. "
                                                   f"Compare it with page {p} by hand before relying on it."}]
    if q["status"] == "moved":
        return [{"kind": "quote-moved", "text": f"The quote is in the PDF word for word, but on page "
                                                 f"{q.get('found_page')} rather than page {p}. The value is supported; "
                                                 "only the page reference was off."}]
    return []


def _mentions(text: str, name: str) -> bool:
    """Whole-word, case-insensitive; skip short generic names like 'id'."""
    if len(name) < 4 and not re.search(r"[\d_]", name):
        return False
    return re.search(rf"(?<![\w]){re.escape(name)}(?![\w])", text, re.IGNORECASE) is not None


def _driver(root: Path, c: str, ir_path: Path, lsb_first: bool):
    """Per-address driver values and usage, plus the program as text."""
    spec_path = root / "drivers" / f"{c}.json"
    if not spec_path.exists():
        return None, None, {}, {}
    from gen.driver import DriverSpec, compile_program
    from gen.regmap import RegMap, RegMapError
    try:
        spec = DriverSpec.load(spec_path)
        prog = compile_program(spec, RegMap.load(ir_path))
    except (RegMapError, ValueError) as e:
        return None, str(e), {}, {}
    values: dict[int, int] = {}
    usage: dict[int, list[str]] = defaultdict(list)
    for i, op in enumerate(prog.ops):
        startup = i < prog.loop_start
        if op.kind == "WR":
            v = ((op.arg & 0xFF) << 8 | op.arg >> 8) if op.wide and lsb_first else op.arg
            values[op.addr] = v
            usage[op.addr].append(f"Written at start-up: 0x{v:0{4 if op.wide else 2}X}" if startup
                                  else f"Written every {spec.period_ms:g} ms: 0x{v:0{4 if op.wide else 2}X}")
        elif op.kind == "RD":
            what = "Read once at start-up" if startup else f"Read every {spec.period_ms:g} ms"
            for a in range(op.addr, op.addr + op.arg):
                if what not in usage[a]:
                    usage[a].append(what)
    program = [{"kind": op.kind, "text": op.comment} for op in prog.ops]
    return program, None, values, usage


def chip_data(root: Path, out: Path, ir: dict, report: dict, score: dict | None) -> dict:
    chip = ir["chip"]
    c = chip.lower()
    checks = {q["path"]: q for q in report.get("quote_checks", [])}
    pdf = root / "datasheets" / report.get("pdf", f"{c}.pdf")
    if not pdf.exists():
        pdf = next((p for p in (root / "datasheets").glob("*.pdf") if p.stem.lower() == c), pdf)
    bus = ir["bus"]
    program, drv_err, values, usage = _driver(root, c, root / "ir" / f"{c}.json",
                                              bus.get("byte_order") == "lsb_first")

    regs = []
    for r in ir["registers"]:
        q = _quote(r["source"], checks.get(r["name"]))
        a = _hex(r["address"])
        width = r["width"]
        fields = []
        for f in r.get("fields", []):
            fq = _quote(f["source"], checks.get(f"{r['name']}.{f['name']}"))
            fields.append({"name": f["name"], "msb": f["msb"], "lsb": f["lsb"], "access": f.get("access"),
                           "description": f.get("description"), "values": f.get("values", []),
                           "source": fq, "issues": _quote_issues(fq)})
        drv = values.get(a)
        regs.append({
            "name": r["name"], "address": r["address"], "width": width, "access": r["access"],
            "reset": r.get("reset"), "description": r.get("description"), "source": q,
            "issues": _quote_issues(q), "fields": fields,
            "used": sorted({"write" if u.startswith("Written") else "read" for u in usage.get(a, [])}, reverse=True),
            "usage": usage.get(a, []),
            "driver_value": None if drv is None else f"0x{drv:0{max(2, width // 4)}X}",
        })
    by_name = {r["name"]: r for r in regs}

    def attach(target_text: str, issue: dict, chip_issues: list) -> None:
        """Attach to the register (or field) a message names, else to the chip."""
        head = target_text.split(":", 1)[0].strip()
        reg_name, _, field_name = head.partition(".")
        r = by_name.get(reg_name)
        if r:
            f = next((f for f in r["fields"] if f["name"] == field_name), None) if field_name else None
            (f or r)["issues"].append(issue)
            return
        hits = [r for r in regs if _mentions(target_text, r["name"])]
        if 1 <= len(hits) <= 3:
            for r in hits:
                r["issues"].append(issue)
        else:
            chip_issues.append(issue)

    chip_issues: list[dict] = []
    for p in report.get("rule_problems", []):
        attach(p, {"kind": "rule", "text": p}, chip_issues)
    for m in (score or {}).get("mismatches", []):
        attach(m, {"kind": "reference", "text": m}, chip_issues)
    notes = ir.get("notes", [])
    for i, n in enumerate(notes):
        issue = {"kind": "note", "text": f"Claude noted while reading the datasheet: {n}", "note": i}
        hits = [r for r in regs if _mentions(n, r["name"])]
        if 1 <= len(hits) <= 3:
            for r in hits:
                r["issues"].append(issue)
        else:
            chip_issues.append(issue)

    bq = _quote(bus.get("source", {}), checks.get("bus"))
    chip_issues.extend(_quote_issues(bq))
    qs = report.get("quotes", {})
    gen_dir = root / "generated" / c
    return {
        "chip": chip, "vendor": ir.get("vendor", ""), "bus": _bus_summary(bus), "bus_source": bq,
        "pdf": _rel(pdf, out) if pdf.exists() else None,
        "model": report.get("model"), "seconds": report.get("seconds"),
        "quotes": {"ok": qs.get("exact", 0) + qs.get("moved", 0), "total": sum(qs.values())},
        "facts": {"correct": score["correct"], "total": score["total"]} if score else None,
        "generated": [_rel(f, out) for f in sorted(gen_dir.iterdir())] if gen_dir.exists() else [],
        "program": program, "driver_error": drv_err,
        "issues": chip_issues, "notes": notes, "registers": regs,
    }


def render(data: dict) -> str:
    page = TEMPLATE.read_text(encoding="utf-8")
    start = page.index(DATA_OPEN) + len(DATA_OPEN)
    end = page.index("</script>", start)
    blob = json.dumps(data, ensure_ascii=False, indent=None, separators=(",", ":"))
    blob = blob.replace("</", "<\\/").replace("\u2028", "\\u2028").replace("\u2029", "\\u2029")
    return page[:start] + "\n" + blob + "\n" + page[end:]


def collect(root: Path, out: Path) -> list[dict]:
    import sys
    sys.path.insert(0, str(root))
    from extract.ir import RegisterMap
    from extract.score import load_reference, score

    chips = []
    for ir_path in sorted((root / "ir").glob("*.json")):
        if ir_path.name.endswith(".report.json"):
            continue
        c = ir_path.stem
        ir = json.loads(ir_path.read_text(encoding="utf-8"))
        rp = root / "ir" / f"{c}.report.json"
        report = json.loads(rp.read_text(encoding="utf-8")) if rp.exists() else {}
        sc = None
        ref = root / "references" / f"{c}.json"
        if ref.exists():
            s = score(RegisterMap.model_validate(ir), load_reference(ref))
            sc = {"correct": s.correct, "total": s.total, "mismatches": s.mismatches}
        chips.append(chip_data(root, out, ir, report, sc))
    return chips


def write_report(root: Path, out: Path) -> Path:
    out.mkdir(parents=True, exist_ok=True)
    chips = collect(root, out)
    for old in out.glob("*.html"):
        old.unlink()
    index = out / "index.html"
    index.write_bytes(render({"chips": chips}).encode("utf-8"))
    for ch in chips:
        (out / f"{ch['chip'].lower()}.html").write_bytes(
            render({"chips": chips, "initial": ch["chip"]}).encode("utf-8"))
    return index
