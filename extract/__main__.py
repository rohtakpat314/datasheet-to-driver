"""Extract a register map from a datasheet PDF.

    python -m extract datasheets/bme280.pdf --chip BME280
    python -m extract datasheets/adxl345.pdf --chip ADXL345 --reference references/adxl345.json

Writes ir/<chip>.json (the IR, with verified page numbers) and
ir/<chip>.report.json (quote checks, rule checks, score, token usage).
"""

from __future__ import annotations

import argparse
import json
import sys
import time
from dataclasses import asdict
from pathlib import Path

import anthropic

from .extractor import ExtractionError, extract_register_map
from .ir import check_ir
from .pdf_pages import candidate_pages, load_pages, subset_pdf
from .provenance import summarize, verify_sources
from .score import load_reference, score

ROOT = Path(__file__).resolve().parent.parent


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("pdf", type=Path)
    ap.add_argument("--chip", required=True, help="part name, e.g. BME280")
    ap.add_argument("--reference", type=Path, help="reference JSON to score against")
    ap.add_argument("--out", type=Path, default=ROOT / "ir")
    ap.add_argument("--max-pages", type=int, default=30)
    ap.add_argument("--effort", default="high", choices=["low", "medium", "high", "xhigh", "max"])
    args = ap.parse_args()

    pages = load_pages(args.pdf)
    chosen = candidate_pages(pages, max_pages=args.max_pages)
    if not chosen:
        print("No register-map pages found (is the PDF scanned images? v1 needs text PDFs).")
        return 1
    print(f"{args.pdf.name}: {len(pages)} pages, sending {len(chosen)}: {chosen}")

    t0 = time.time()
    try:
        result = extract_register_map(subset_pdf(args.pdf, chosen), args.chip, chosen, effort=args.effort)
    except ExtractionError as e:
        print(f"Extraction failed: {e}")
        return 1
    except anthropic.AuthenticationError:
        print("Not authenticated: run `ant auth login`, or set ANTHROPIC_API_KEY.")
        return 1
    except anthropic.APIConnectionError:
        print("Could not reach the Claude API; check the network connection.")
        return 1
    except anthropic.APIStatusError as e:
        print(f"Claude API error {e.status_code}: {e.message}")
        return 1
    elapsed = time.time() - t0
    ir = result.ir

    checks = verify_sources(ir, pages)
    quote_summary = summarize(checks)
    rule_problems = check_ir(ir)

    print(f"Extracted {len(ir.registers)} registers in {elapsed:.0f} s "
          f"({result.input_tokens} in / {result.output_tokens} out tokens, model {result.model})")
    print(f"Quotes: {quote_summary}")
    print(f"Rule checks: {'all passed' if not rule_problems else f'{len(rule_problems)} problems'}")
    for p in rule_problems:
        print(f"  - {p}")
    for c in checks:
        if c.status == "missing":
            print(f"  ? {c.path}: quote not found in PDF: {c.quote[:70]!r}")

    report: dict = {
        "pdf": args.pdf.name,
        "pages_sent": chosen,
        "model": result.model,
        "request_id": result.request_id,
        "seconds": round(elapsed, 1),
        "usage": {"input_tokens": result.input_tokens, "output_tokens": result.output_tokens},
        "quotes": quote_summary,
        "quote_checks": [asdict(c) for c in checks],
        "rule_problems": rule_problems,
    }

    if args.reference:
        sc = score(ir, load_reference(args.reference))
        print(f"Score vs {args.reference.name}: {sc.correct}/{sc.total} = {sc.accuracy:.1%}  (PDR target: 95%)")
        for m in sc.mismatches:
            print(f"  x {m}")
        if sc.extra_registers:
            print(f"  + {len(sc.extra_registers)} registers not in the reference (not scored)")
        report["score"] = {"correct": sc.correct, "total": sc.total, "accuracy": sc.accuracy,
                           "mismatches": sc.mismatches, "extra_registers": sc.extra_registers}

    args.out.mkdir(parents=True, exist_ok=True)
    stem = args.chip.lower()
    (args.out / f"{stem}.json").write_text(ir.model_dump_json(indent=2), encoding="utf-8")
    (args.out / f"{stem}.report.json").write_text(json.dumps(report, indent=2), encoding="utf-8")
    print(f"Wrote {args.out / f'{stem}.json'} and the report beside it.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
