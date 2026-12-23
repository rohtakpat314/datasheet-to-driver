"""Build a full IR from a hand-written reference (references/<chip>.json).

Used as a stand-in until a chip's datasheet has been extracted, and by tests.
Every source quote says it came from the reference, so a stand-in IR can never
be mistaken for an extraction.

    python -m extract.reference references/adxl345.json --out ir/adxl345.json
"""

from __future__ import annotations

import argparse
import json
from pathlib import Path

from .ir import Access, Bus, FieldDef, Protocol, Register, RegisterMap, Source

STAND_IN_NOTE = "STAND-IN: built from the hand-written reference, not extracted from the datasheet."


def reference_to_ir(ref: dict, page: int | None = None, quote: str | None = None) -> RegisterMap:
    def src(text: str) -> Source:
        return Source(page=page, quote=quote.format(text=text) if quote else f"reference: {text}")

    regs = []
    for r in ref["registers"]:
        fields = [
            FieldDef(name=f["name"], msb=f["msb"], lsb=f["lsb"], access=Access(f.get("access", r["access"])),
                     description="", source=src(f"{f['name']} bits {f['msb']}:{f['lsb']}"))
            for f in r.get("fields", [])
        ]
        regs.append(Register(
            name=r["name"], address=r["address"], width=r.get("width", 8), access=Access(r["access"]),
            reset=r.get("reset"), description=r.get("description", ""), fields=fields,
            source=src(f"{r['address']} {r['name']} reset {r.get('reset')}"),
        ))
    b = ref["bus"]
    bus = Bus(
        protocols=[Protocol(p) for p in b["protocols"]], i2c_addresses=b.get("i2c_addresses", []),
        i2c_max_hz=b.get("i2c_max_hz"), spi_modes=b.get("spi_modes", []), spi_max_hz=b.get("spi_max_hz"),
        spi_read_bit=b.get("spi_read_bit"), spi_read_is_one=b.get("spi_read_is_one"),
        spi_multibyte_bit=b.get("spi_multibyte_bit"), spi_address_bits=b.get("spi_address_bits"),
        source=src("serial interface"),
    )
    return RegisterMap(chip=ref["chip"], vendor=ref.get("vendor", ""), bus=bus, registers=regs,
                       notes=[STAND_IN_NOTE])


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("reference", type=Path)
    ap.add_argument("--out", type=Path, required=True)
    args = ap.parse_args()
    ir = reference_to_ir(json.loads(args.reference.read_text(encoding="utf-8")))
    args.out.parent.mkdir(parents=True, exist_ok=True)
    args.out.write_text(ir.model_dump_json(indent=2), encoding="utf-8")
    print(f"wrote {args.out} (stand-in from {args.reference.name})")


if __name__ == "__main__":
    main()
