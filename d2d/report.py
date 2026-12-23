"""Static HTML report: one page per extracted chip plus an index.

Every register and field shows the verbatim datasheet quote it came from, a
verified/not-found badge from the provenance check, and a link that opens the
PDF at that page. Self-contained: no network, no JavaScript framework.
"""

from __future__ import annotations

import html
import json
import os
from pathlib import Path

CSS = """
:root { --fg:#1d1d1f; --muted:#6e6e73; --line:#e5e5ea; --ok:#1a7f37; --bad:#c62828; --accent:#2457d6; --bg:#fff; --soft:#f6f7f9; }
@media (prefers-color-scheme: dark) { :root { --fg:#f2f2f7; --muted:#a1a1a6; --line:#38383a; --ok:#4ac26b; --bad:#ff6b6b; --accent:#7ea6ff; --bg:#111113; --soft:#1c1c1f; } }
* { box-sizing: border-box; }
body { font: 15px/1.5 system-ui, -apple-system, Segoe UI, sans-serif; color: var(--fg); background: var(--bg); margin: 0; }
main { max-width: 1180px; margin: 0 auto; padding: 32px 24px 64px; }
h1 { font-size: 28px; margin: 0 0 4px; } h2 { font-size: 19px; margin: 32px 0 8px; }
.sub { color: var(--muted); margin: 0 0 24px; }
a { color: var(--accent); text-decoration: none; } a:hover { text-decoration: underline; }
table { border-collapse: collapse; width: 100%; font-size: 14px; }
th, td { text-align: left; padding: 7px 10px; border-bottom: 1px solid var(--line); vertical-align: top; }
th { color: var(--muted); font-weight: 600; font-size: 12px; text-transform: uppercase; letter-spacing: .03em; }
td.num, th.num { text-align: right; font-variant-numeric: tabular-nums; }
code, .mono { font-family: ui-monospace, Consolas, monospace; font-size: 13px; }
.badge { display: inline-block; padding: 1px 7px; border-radius: 10px; font-size: 12px; font-weight: 600; }
.okb { color: var(--ok); border: 1px solid var(--ok); } .badb { color: var(--bad); border: 1px solid var(--bad); }
.quote { color: var(--muted); font-style: italic; }
.fields { margin: 4px 0 0; padding: 0; list-style: none; font-size: 13px; }
.fields li { margin: 2px 0; }
.cards { display: grid; grid-template-columns: repeat(auto-fit, minmax(170px, 1fr)); gap: 12px; margin: 16px 0; }
.card { background: var(--soft); border-radius: 10px; padding: 12px 14px; }
.card b { display: block; font-size: 22px; } .card span { color: var(--muted); font-size: 13px; }
.notes li { margin: 4px 0; }
"""


def esc(x) -> str:
    return html.escape(str(x)) if x is not None else ""


def page(title: str, body: str) -> str:
    return (f"<!DOCTYPE html><html lang='en'><head><meta charset='utf-8'><meta name='viewport' "
            f"content='width=device-width,initial-scale=1'><title>{esc(title)}</title><style>{CSS}</style>"
            f"</head><body><main>{body}</main></body></html>")


def pdf_link(pdf_rel: str | None, pg: int | None) -> str:
    if not pg:
        return ""
    if not pdf_rel:
        return f"p.{pg}"
    return f"<a href='{esc(pdf_rel)}#page={pg}' target='_blank'>p.{pg}</a>"


def badge(status: str | None) -> str:
    if status in ("exact", "moved"):
        return "<span class='badge okb' title='quote found in the PDF text'>verified</span>"
    if status == "partial":
        return "<span class='badge badb' title='most words found together'>partial</span>"
    if status == "missing":
        return "<span class='badge badb' title='quote not found: review by hand'>not found</span>"
    return ""


def chip_page(root: Path, out: Path, ir: dict, report: dict, score: dict | None) -> str:
    chip = ir["chip"]
    c = chip.lower()
    pdf = root / "datasheets" / report.get("pdf", f"{c}.pdf")
    pdf_rel = os.path.relpath(pdf, out).replace(os.sep, "/") if pdf.exists() else None
    status = {q["path"]: q["status"] for q in report.get("quote_checks", [])}
    bus = ir["bus"]

    facts = []
    if bus.get("i2c_addresses"):
        facts.append(f"I2C {', '.join(bus['i2c_addresses'])}" + (f" up to {bus['i2c_max_hz'] / 1e3:g} kHz" if bus.get("i2c_max_hz") else ""))
    if bus.get("spi_modes"):
        facts.append(f"SPI mode {', '.join(map(str, bus['spi_modes']))}" + (f" up to {bus['spi_max_hz'] / 1e6:g} MHz" if bus.get("spi_max_hz") else ""))
    q = report.get("quotes", {})
    verified = q.get("exact", 0) + q.get("moved", 0)
    cards = [
        (len(ir["registers"]), "registers"),
        (f"{verified} / {sum(q.values())}", "quotes found in the PDF"),
        (f"{score['correct']} / {score['total']}" if score else "no reference", "facts vs reference"),
        (f"{report.get('seconds', 0):.0f} s", f"model {report.get('model', '')}"),
    ]
    body = [f"<p><a href='index.html'>&larr; all chips</a></p>",
            f"<h1>{esc(chip)}</h1><p class='sub'>{esc(ir.get('vendor', ''))} &middot; {esc(' · '.join(facts))} &middot; "
            f"bus source {pdf_link(pdf_rel, bus['source'].get('page'))} {badge(status.get('bus'))}</p>",
            "<div class='cards'>" + "".join(f"<div class='card'><b>{esc(v)}</b><span>{esc(k)}</span></div>" for v, k in cards) + "</div>"]

    gen_dir = root / "generated" / c
    if gen_dir.exists():
        links = " &middot; ".join(f"<a href='{esc(os.path.relpath(f, out).replace(os.sep, '/'))}'><code>{esc(f.name)}</code></a>"
                                  for f in sorted(gen_dir.iterdir()))
        body.append(f"<p>Generated: {links}</p>")

    rows = []
    for reg in sorted(ir["registers"], key=lambda r: int(r["address"], 16)):
        fields = "".join(
            f"<li><code>[{f['msb']}:{f['lsb']}]</code> {esc(f['name'])} {badge(status.get(reg['name'] + '.' + f['name']))}</li>"
            for f in sorted(reg.get("fields", []), key=lambda f: -f["msb"]))
        src = reg["source"]
        rows.append(
            f"<tr><td class='mono'>{esc(reg['address'])}</td><td><b>{esc(reg['name'])}</b>"
            f"{'<ul class=fields>' + fields + '</ul>' if fields else ''}</td>"
            f"<td>{esc(reg['access'])}</td><td class='num'>{reg['width']}</td><td class='mono'>{esc(reg.get('reset') or '—')}</td>"
            f"<td>{pdf_link(pdf_rel, src.get('page'))} {badge(status.get(reg['name']))}"
            f"<div class='quote'>&ldquo;{esc(src['quote'])}&rdquo;</div></td></tr>")
    body.append("<h2>Register map</h2><table><tr><th>Address</th><th>Register and fields</th><th>Access</th>"
                "<th class='num'>Bits</th><th>Reset</th><th>Datasheet source</th></tr>" + "".join(rows) + "</table>")

    if score:
        mm = score.get("mismatches", [])
        body.append("<h2>Against the hand-checked reference</h2>"
                    + ("<p>All facts match.</p>" if not mm else "<ul>" + "".join(f"<li>{esc(m)}</li>" for m in mm) + "</ul>"))
    if ir.get("notes"):
        body.append("<h2>What Claude noted in the datasheet</h2><ul class='notes'>"
                    + "".join(f"<li>{esc(n)}</li>" for n in ir["notes"]) + "</ul>")
    return page(f"{chip} register map", "".join(body))


def write_report(root: Path, out: Path) -> Path:
    import sys
    sys.path.insert(0, str(root))
    from extract.ir import RegisterMap
    from extract.score import load_reference, score

    out.mkdir(parents=True, exist_ok=True)
    rows = []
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
        (out / f"{c}.html").write_bytes(chip_page(root, out, ir, report, sc).encode("utf-8"))
        q = report.get("quotes", {})
        drv = "yes" if (root / "drivers" / f"{c}.json").exists() else "—"
        facts = f"{sc['correct']} / {sc['total']}" if sc else "—"
        rows.append(
            f"<tr><td><a href='{c}.html'><b>{esc(ir['chip'])}</b></a></td><td>{esc(ir.get('vendor', ''))}</td>"
            f"<td>{esc('/'.join(ir['bus']['protocols']).upper())}</td><td class='num'>{len(ir['registers'])}</td>"
            f"<td class='num'>{q.get('exact', 0) + q.get('moved', 0)} / {sum(q.values())}</td>"
            f"<td class='num'>{facts}</td>"
            f"<td>{drv}</td></tr>")
    body = ("<h1>Datasheet-to-driver</h1><p class='sub'>Register maps extracted from datasheet PDFs by Claude. "
            "Every value carries a verbatim quote, checked against the PDF text; click a page number to open the datasheet there.</p>"
            "<table><tr><th>Chip</th><th>Vendor</th><th>Bus</th><th class='num'>Registers</th>"
            "<th class='num'>Quotes verified</th><th class='num'>Facts vs reference</th><th>Driver</th></tr>"
            + "".join(rows) + "</table>")
    index = out / "index.html"
    index.write_bytes(page("Datasheet-to-driver", body).encode("utf-8"))
    return index
