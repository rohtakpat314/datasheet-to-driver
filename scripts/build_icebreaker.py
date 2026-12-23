"""Synthesize, place and route, and pack the iCEBreaker bitstream.

    python scripts/build_icebreaker.py

Uses the YoWASP builds of Yosys and nextpnr installed in the venv (pip), so no
system toolchain is needed. Output: build/icebreaker/top_icebreaker.bin plus a
utilization and timing summary checked against the PDR targets (PR-3).
"""

from __future__ import annotations

import json
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
RTL = ROOT / "rtl"
OUT = ROOT / "build" / "icebreaker"
BIN_DIR = Path(sys.executable).parent  # venv Scripts/ or bin/

SOURCES = [
    RTL / "i2c" / "i2c_byte_engine.sv",
    RTL / "i2c" / "i2c_reg_master.sv",
    RTL / "uart" / "uart_tx.sv",
    RTL / "core" / "reg_sequencer.sv",
    RTL / "programs" / "bme280_program.sv",
    RTL / "core" / "sensor_system.sv",
    RTL / "boards" / "icebreaker" / "top_icebreaker.sv",
]
TOP = "top_icebreaker"
PCF = ROOT / "constraints" / "icebreaker.pcf"
PCF_SPI = ROOT / "constraints" / "icebreaker_spi.pcf"
SPI_SOURCES = [
    RTL / "spi" / "spi_reg_master.sv",
    RTL / "uart" / "uart_tx.sv",
    RTL / "core" / "reg_sequencer.sv",
    RTL / "core" / "spi_sensor_system.sv",
]

# PDR PR-3: generated controller meets 50 MHz and uses under 15% of LUTs.
TARGET_FMAX_MHZ = 50.0
TARGET_LUT_PCT = 15.0


def tool(name: str) -> str:
    exe = BIN_DIR / (f"yowasp-{name}.exe" if sys.platform == "win32" else f"yowasp-{name}")
    if not exe.exists():
        sys.exit(f"{exe} not found: run  pip install -r requirements.txt")
    return str(exe)


def run(step: str, cmd: list[str], log: Path) -> None:
    print(f"[{step}] ...", flush=True)
    with log.open("w") as f:
        result = subprocess.run(cmd, stdout=f, stderr=subprocess.STDOUT, cwd=OUT)
    if result.returncode != 0:
        print(log.read_text(encoding="utf-8")[-3000:])
        sys.exit(f"[{step}] failed (exit {result.returncode}); full log: {log}")


def main() -> int:
    import argparse
    ap = argparse.ArgumentParser(description="Build the iCEBreaker bitstream.")
    ap.add_argument("--generated", metavar="CHIP",
                    help="use generated/<chip>/<chip>_program.sv instead of the hand-written ROM")
    args = ap.parse_args()

    global OUT
    sources = list(SOURCES)
    defines = ""
    top, pcf_src = TOP, PCF
    if args.generated:
        chip = args.generated.lower()
        rom = ROOT / "generated" / chip / f"{chip}_program.sv"
        if not rom.exists():
            sys.exit(f"{rom} not found: run  python -m gen drivers/{chip}.json")
        bus = json.loads((ROOT / "drivers" / f"{chip}.json").read_text(encoding="utf-8"))["bus"]
        defines = f"-DSENSOR_PROGRAM={chip}_program "
        if bus == "spi":
            sources = SPI_SOURCES + [rom, ROOT / "generated" / chip / f"{chip}_system.sv",
                                     RTL / "boards" / "icebreaker" / "top_icebreaker_spi.sv"]
            defines += f"-DSENSOR_SYSTEM={chip}_system "
            top, pcf_src = "top_icebreaker_spi", PCF_SPI
        else:
            sources[sources.index(RTL / "programs" / "bme280_program.sv")] = rom
            spec = json.loads((ROOT / "drivers" / f"{chip}.json").read_text(encoding="utf-8"))
            if spec.get("i2c_address"):
                defines += f"-DSENSOR_I2C_ADDR={int(spec['i2c_address'], 16)} "
        OUT = ROOT / "build" / f"icebreaker_{chip}_generated"
        print(f"Using generated {bus.upper()} driver: {rom.parent.relative_to(ROOT)}")

    OUT.mkdir(parents=True, exist_ok=True)
    json_out = OUT / f"{top}.json"
    asc = OUT / f"{top}.asc"
    bin_out = OUT / f"{top}.bin"
    report = OUT / "nextpnr_report.json"

    # The WebAssembly tools only see files under their working directory.
    pcf = OUT / pcf_src.name
    pcf.write_text(pcf_src.read_text(encoding="utf-8"), encoding="utf-8")

    files = " ".join(f'"{p.as_posix()}"' for p in sources)
    run("yosys", [tool("yosys"), "-p",
                  f"read_verilog -sv {defines}{files}; synth_ice40 -top {top} -json {json_out.name}"],
        OUT / "yosys.log")
    run("nextpnr", [tool("nextpnr-ice40"), "--up5k", "--package", "sg48",
                    "--json", json_out.name, "--pcf", pcf.name, "--asc", asc.name,
                    "--freq", "12", "--report", report.name, "--seed", "1"],
        OUT / "nextpnr.log")
    run("icepack", [tool("icepack"), asc.name, bin_out.name], OUT / "icepack.log")

    rep = json.loads(report.read_text(encoding="utf-8"))
    lc = rep["utilization"]["ICESTORM_LC"]
    io = rep["utilization"]["SB_IO"]
    lut_pct = 100.0 * lc["used"] / lc["available"]
    fmax = min(v["achieved"] for v in rep["fmax"].values())

    print()
    print(f"Bitstream:  {bin_out.relative_to(ROOT)} ({bin_out.stat().st_size} bytes)")
    print(f"Logic:      {lc['used']} / {lc['available']} LCs ({lut_pct:.1f}%)   target < {TARGET_LUT_PCT:.0f}%")
    print(f"I/O:        {io['used']} / {io['available']} SB_IO")
    print(f"Fmax:       {fmax:.1f} MHz (runs at 12 MHz)   target >= {TARGET_FMAX_MHZ:.0f} MHz")
    ok = lut_pct < TARGET_LUT_PCT and fmax >= TARGET_FMAX_MHZ
    print("PR-3:       " + ("PASS" if ok else "FAIL"))
    return 0 if ok else 1


if __name__ == "__main__":
    sys.exit(main())
