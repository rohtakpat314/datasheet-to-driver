"""Build the DE1-SoC (Cyclone V) bitstream with Intel Quartus Prime Lite.

    python scripts/build_de1soc.py                     # hand-written BME280 driver
    python scripts/build_de1soc.py --generated tmp117  # a generated I2C driver
    python scripts/build_de1soc.py --program           # also load it onto the board

Writes a Quartus project to build/de1soc/ and, if Quartus is installed,
compiles it to build/de1soc/output_files/top_de1soc.sof. Without Quartus it
stops after writing the project, which you can open in the Quartus GUI.
"""

from __future__ import annotations

import argparse
import glob
import json
import os
import shutil
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
RTL = ROOT / "rtl"
OUT = ROOT / "build" / "de1soc"
SOURCES = [
    RTL / "i2c" / "i2c_byte_engine.sv",
    RTL / "i2c" / "i2c_reg_master.sv",
    RTL / "uart" / "uart_tx.sv",
    RTL / "core" / "reg_sequencer.sv",
    RTL / "core" / "sensor_system.sv",
    RTL / "boards" / "de1soc" / "top_de1soc.sv",
]


def find_quartus(name: str) -> str | None:
    """quartus_sh / quartus_pgm on PATH or in the default install folders."""
    if shutil.which(name):
        return shutil.which(name)
    exe = name + (".exe" if sys.platform == "win32" else "")
    roots = ["C:/intelFPGA_lite/*/quartus/bin64", "C:/intelFPGA/*/quartus/bin64",
             "C:/altera_lite/*/quartus/bin64", os.path.expanduser("~/intelFPGA_lite/*/quartus/bin"),
             "/opt/intelFPGA_lite/*/quartus/bin"]
    hits = sorted(p for r in roots for p in glob.glob(os.path.join(r, exe)))
    return hits[-1] if hits else None


def write_project(chip: str | None) -> Path:
    OUT.mkdir(parents=True, exist_ok=True)
    sources = list(SOURCES)
    macros = []
    if chip:
        spec = json.loads((ROOT / "drivers" / f"{chip}.json").read_text(encoding="utf-8"))
        if spec["bus"] != "i2c":
            sys.exit(f"{chip}: the DE1-SoC top supports I2C drivers so far (this spec uses {spec['bus'].upper()})")
        rom = ROOT / "generated" / chip / f"{chip}_program.sv"
        if not rom.exists():
            sys.exit(f"{rom} not found: run  d2d build {chip}")
        sources.insert(4, rom)
        macros.append(f"SENSOR_PROGRAM={chip}_program")
        if spec.get("i2c_address"):
            macros.append(f"SENSOR_I2C_ADDR={int(spec['i2c_address'], 16)}")
    else:
        sources.insert(4, RTL / "programs" / "bme280_program.sv")

    qsf = (ROOT / "constraints" / "de1soc.qsf").read_text(encoding="utf-8")
    qsf += "\n# Added by scripts/build_de1soc.py\n"
    qsf += "".join(f'set_global_assignment -name SYSTEMVERILOG_FILE "{s.as_posix()}"\n' for s in sources)
    qsf += "".join(f'set_global_assignment -name VERILOG_MACRO "{m}"\n' for m in macros)
    (OUT / "top_de1soc.qsf").write_text(qsf, encoding="utf-8")
    (OUT / "top_de1soc.qpf").write_text('PROJECT_REVISION = "top_de1soc"\n', encoding="utf-8")
    shutil.copy(ROOT / "constraints" / "de1soc.sdc", OUT / "de1soc.sdc")
    return OUT / "top_de1soc.qpf"


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--generated", metavar="CHIP", help="use generated/<chip>/<chip>_program.sv (I2C drivers)")
    ap.add_argument("--program", action="store_true", help="load the .sof onto the board over USB-Blaster")
    args = ap.parse_args()

    project = write_project(args.generated.lower() if args.generated else None)
    print(f"Quartus project: {project}")

    qsh = find_quartus("quartus_sh")
    if not qsh:
        print("Quartus Prime Lite not found. Install it (free, from Intel) with Cyclone V device support,\n"
              f"then rerun this script, or open {project} in Quartus and click Compile.")
        return 1
    print("Compiling with Quartus (a few minutes)...", flush=True)
    r = subprocess.run([qsh, "--flow", "compile", "top_de1soc"], cwd=OUT)
    if r.returncode:
        print(f"Quartus failed; see {OUT / 'output_files'} for the reports.")
        return r.returncode
    sof = OUT / "output_files" / "top_de1soc.sof"
    print(f"Bitstream: {sof}")
    sta = OUT / "output_files" / "top_de1soc.sta.summary"
    if sta.exists():
        slack = [l for l in sta.read_text(encoding="utf-8", errors="replace").splitlines() if "Slack" in l]
        print("Timing:", slack[0].split(":", 1)[-1].strip() if slack else "see the .sta reports")

    if args.program:
        pgm = find_quartus("quartus_pgm")
        if not pgm:
            print("quartus_pgm not found; program the .sof from the Quartus Programmer instead.")
            return 1
        # The DE1-SoC JTAG chain is HPS first, FPGA second: hence @2.
        return subprocess.run([pgm, "-m", "jtag", "-o", f"p;{sof}@2"], cwd=OUT).returncode
    return 0


if __name__ == "__main__":
    sys.exit(main())
