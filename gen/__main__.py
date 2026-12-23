"""Generate a driver from a driver spec and its extracted IR.

    python -m gen drivers/bme280.json

Writes generated/<chip>/<chip>_program.sv and generated/<chip>/<chip>_regs.h.
"""

from __future__ import annotations

import argparse
import sys
from pathlib import Path

from . import c_header, spi_bus, sv_program
from .driver import DriverSpec, compile_program
from .regmap import RegMap, RegMapError

ROOT = Path(__file__).resolve().parent.parent


def build(spec_path: Path, out_root: Path) -> list[Path]:
    spec = DriverSpec.load(spec_path)
    rm = RegMap.load(spec.ir_path(spec_path))
    out = out_root / spec.chip.lower()
    out.mkdir(parents=True, exist_ok=True)
    # The header needs only the register map, so write it even if the program can't be built.
    header = out / f"{spec.chip.lower()}_regs.h"
    header.write_bytes(c_header.generate(rm).encode("utf-8"))
    prog = compile_program(spec, rm)
    files = {
        out / f"{sv_program.module_name(spec.chip)}.sv": sv_program.generate(prog),
        header: c_header.generate(rm),
    }
    if spec.bus == "spi":
        sb = spi_bus.spi_bus(rm, mode=spec.spi_mode, spi_hz=spec.spi_hz)
        files[out / f"{spi_bus.system_module_name(spec.chip)}.sv"] = spi_bus.generate_system(rm, sb)
    for path, text in files.items():
        path.write_bytes(text.encode("utf-8"))  # no BOM, LF endings
    return list(files)


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("specs", type=Path, nargs="+")
    ap.add_argument("--out", type=Path, default=ROOT / "generated")
    args = ap.parse_args()
    for spec_path in args.specs:
        try:
            for p in build(spec_path, args.out):
                print(f"wrote {p.relative_to(ROOT) if p.is_relative_to(ROOT) else p}")
        except RegMapError as e:
            print(f"{spec_path}: {e}")
            return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
