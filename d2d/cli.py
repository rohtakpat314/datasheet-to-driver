"""d2d: datasheet PDF -> verified FPGA driver, in one command.

    d2d doctor                     check your setup and say how to fix anything missing
    d2d build datasheets/x.pdf     extract, draft a spec, generate, simulate, build a bitstream
    d2d build lis3dh               same, reusing ir/lis3dh.json (no API call)
    d2d report [chip]              HTML pages: register maps with datasheet quotes and page links
    d2d bench                      accuracy table for every chip with a reference (BENCHMARK.md)
    d2d list                       chips that have an extracted register map
"""

from __future__ import annotations

import argparse
import importlib.util
import json
import os
import shutil
import subprocess
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
PY = sys.executable

GREEN, RED, YELLOW, BOLD, END = ("\033[32m", "\033[31m", "\033[33m", "\033[1m", "\033[0m") \
    if sys.stdout.isatty() and os.name != "nt" or os.environ.get("WT_SESSION") else ("",) * 5


def ok(msg: str) -> None:
    print(f"  {GREEN}OK{END}    {msg}")


def bad(msg: str, fix: str = "") -> None:
    print(f"  {RED}FAIL{END}  {msg}" + (f"\n          fix: {fix}" if fix else ""))


def warn(msg: str, fix: str = "") -> None:
    print(f"  {YELLOW}WARN{END}  {msg}" + (f"\n          fix: {fix}" if fix else ""))


def step(n: int, total: int, msg: str) -> None:
    print(f"\n{BOLD}[{n}/{total}] {msg}{END}", flush=True)


def run(cmd: list[str], quiet: bool = False) -> tuple[int, str]:
    env = dict(os.environ, PYTHONIOENCODING="utf-8")
    p = subprocess.run(cmd, cwd=ROOT, env=env, capture_output=True, text=True, encoding="utf-8", errors="replace")
    out = p.stdout + p.stderr
    out = "\n".join(l for l in out.splitlines() if "fontTools" not in l)
    if not quiet:
        print(out.rstrip())
    return p.returncode, out


# --- doctor -------------------------------------------------------------------

def find_iverilog() -> str | None:
    found = shutil.which("iverilog")
    if found:
        return found
    for guess in (r"C:\iverilog\bin\iverilog.exe", "/usr/bin/iverilog", "/usr/local/bin/iverilog",
                  "/opt/homebrew/bin/iverilog"):
        if Path(guess).exists():
            return guess
    return None


def has_credentials() -> bool:
    if os.environ.get("ANTHROPIC_API_KEY") or os.environ.get("ANTHROPIC_AUTH_TOKEN"):
        return True
    return (Path.home() / ".config" / "anthropic").exists()


def cmd_doctor(_args=None) -> int:
    print(f"{BOLD}d2d doctor{END}: checking what each step needs\n")
    failures = 0
    if sys.version_info >= (3, 10):
        ok(f"Python {sys.version.split()[0]}")
    else:
        failures += 1
        bad(f"Python {sys.version.split()[0]} is too old", "install Python 3.11 and recreate the venv")
    missing = [m for m in ("anthropic", "pypdf", "pydantic", "cocotb", "cryptography") if not importlib.util.find_spec(m)]
    if missing:
        failures += 1
        bad(f"missing Python packages: {', '.join(missing)}", "pip install -e .")
    else:
        ok("Python packages installed")
    iv = find_iverilog()
    if iv:
        ok(f"Icarus Verilog: {iv}")
        if not shutil.which("iverilog"):
            warn("iverilog is not on PATH; d2d adds it for its own runs", f"add {Path(iv).parent} to PATH")
    else:
        failures += 1
        bad("Icarus Verilog not found (needed for simulation)",
            "Windows: https://bleyer.org/icarus/  macOS: brew install icarus-verilog  Linux: apt install iverilog")
    exe = ".exe" if os.name == "nt" else ""
    yosys = Path(PY).parent / f"yowasp-yosys{exe}"
    if yosys.exists():
        ok("FPGA toolchain (YoWASP Yosys + nextpnr, no system install needed)")
    else:
        warn("FPGA toolchain not installed (only needed for bitstreams)", "pip install -e .")
    if has_credentials():
        ok("Claude API credentials found (needed only to extract a new datasheet)")
    else:
        warn("no Claude API credentials (only needed to extract a new datasheet)",
             "run `ant auth login`, or set ANTHROPIC_API_KEY yourself (never paste it into a chat)")
    pdfs = sorted((ROOT / "datasheets").glob("*.pdf"))
    irs = sorted((ROOT / "ir").glob("*.json"))
    ok(f"{len([p for p in irs if not p.name.endswith('.report.json')])} extracted chips in ir/, "
       f"{len(pdfs)} PDFs in datasheets/")
    print()
    if failures:
        print(f"{RED}{failures} problem(s) to fix first.{END}")
    else:
        print(f"{GREEN}Ready.{END} Try:  d2d build bme280")
    return 1 if failures else 0


# --- build --------------------------------------------------------------------

def resolve(target: str, chip: str | None) -> tuple[str, Path | None]:
    """A PDF path or a chip name -> (chip, pdf or None)."""
    p = Path(target)
    if p.suffix.lower() == ".pdf":
        if not p.is_absolute():
            p = (Path.cwd() / p)
        if not p.exists():
            sys.exit(f"{p} not found. Put the datasheet PDF in datasheets/ and try again.")
        return (chip or p.stem).upper(), p
    name = (chip or target).upper()
    pdf = next((q for q in (ROOT / "datasheets").glob("*.pdf") if q.stem.lower() == name.lower()), None)
    return name, pdf


def cmd_build(args) -> int:
    chip, pdf = resolve(args.target, args.chip)
    c = chip.lower()
    ir = ROOT / "ir" / f"{c}.json"
    spec = ROOT / "drivers" / f"{c}.json"
    ref = ROOT / "references" / f"{c}.json"
    total = 5 if not args.no_bitstream else 4
    t0 = time.time()
    iv = find_iverilog()
    if iv and not shutil.which("iverilog"):
        os.environ["PATH"] = str(Path(iv).parent) + os.pathsep + os.environ["PATH"]
    print(f"{BOLD}d2d build {chip}{END}")

    step(1, total, "Register map")
    is_stand_in = ir.exists() and "STAND-IN" in ir.read_text(encoding="utf-8")
    if ir.exists() and not args.re_extract and not is_stand_in:
        ok(f"using {ir.relative_to(ROOT)} (add --re-extract to call Claude again)")
    else:
        if pdf is None:
            print(f"  No register map for {chip} yet and no PDF to extract it from.\n"
                  f"  Put the datasheet in datasheets/{c}.pdf, then run:  d2d build datasheets/{c}.pdf")
            return 1
        if not has_credentials():
            bad("extracting needs Claude API credentials",
                "run `ant auth login`, or set ANTHROPIC_API_KEY yourself, then rerun")
            return 1
        print(f"  extracting {pdf.name} with Claude (about 1-2 minutes, about $0.50-0.90)...", flush=True)
        cmd = [PY, "-m", "extract", str(pdf), "--chip", chip]
        if ref.exists():
            cmd += ["--reference", str(ref)]
        code, _ = run(cmd)
        if code:
            bad("extraction failed (see above)")
            return 1

    try:
        info = json.loads(ir.read_text(encoding="utf-8"))
        ok(f"{len(info['registers'])} registers, bus {'/'.join(info['bus']['protocols']).upper()}"
           + (f", I2C address {', '.join(info['bus']['i2c_addresses'])}" if info['bus'].get('i2c_addresses') else ""))
    except (OSError, ValueError, KeyError):
        pass

    def still_have_map() -> None:
        print(f"          The register map was still extracted. See it with:  d2d report {c}")

    step(2, total, "Driver spec")
    drafted = False
    if spec.exists():
        ok(f"using {spec.relative_to(ROOT)}")
    else:
        drafted = True
        sys.path.insert(0, str(ROOT))
        from gen.draft import draft_spec
        from gen.regmap import RegMap
        from gen.regmap import RegMapError
        try:
            draft = draft_spec(RegMap.load(ir), f"../ir/{c}.json", bus=args.bus)
        except RegMapError as e:
            bad(f"can't draft a driver: {e}")
            still_have_map()
            return 1
        spec.write_bytes((json.dumps(draft, indent=2) + "\n").encode("utf-8"))
        ok(f"drafted {spec.relative_to(ROOT)}: reads "
           f"{', '.join(s.get('read', '') for s in draft['init'] + draft['loop']) or 'nothing'}")
        print(f"          {draft['_todo']}")

    step(3, total, "Generate SystemVerilog and C header")
    code, out = run([PY, "-m", "gen", str(spec)], quiet=True)
    if code:
        bad(out.strip().splitlines()[-1].split(": ", 1)[-1] if out.strip() else "generation failed")
        if drafted:
            spec.unlink()
            print(f"          removed the drafted spec; generated/{c}/{c}_regs.h is kept")
        still_have_map()
        return 1
    for line in out.strip().splitlines():
        ok(line.replace("wrote ", ""))

    step(4, total, "Simulate the generated driver against a chip model built from the register map")
    if not find_iverilog():
        bad("Icarus Verilog not found", "run `d2d doctor`")
        return 1
    code, out = run([PY, "-m", "pytest", "sim/test_runner.py", "-q", "-k", f"test_generated_driver and {c}",
                     "-p", "no:cacheprovider"], quiet=True)
    if code:
        why = [l.strip() for l in out.splitlines() if "AssertionError" in l or "timed out" in l]
        print("\n".join(why[:3]) if why else out[-3000:])
        bad("simulation failed", f"full log: pytest sim/test_runner.py -k {c}; waveform: build/sim_gen_{c}/")
        still_have_map()
        return 1
    ok("bus traffic matches the spec, no illegal register writes, datasheet bus limits respected")

    if not args.no_bitstream:
        step(5, total, "Build the iCE40 bitstream (iCEBreaker)")
        code, out = run([PY, "scripts/build_icebreaker.py", "--generated", c], quiet=True)
        summary = [l for l in out.splitlines() if l.split(":")[0].strip() in ("Bitstream", "Logic", "Fmax", "PR-3")]
        for l in summary:
            print(f"          {l.strip()}")
        if code:
            bad("bitstream build failed")
            return 1

    print(f"\n{GREEN}{BOLD}Done in {time.time() - t0:.0f} s.{END} Outputs in generated/{c}/. "
          f"See the register map with datasheet quotes:  d2d report {c}")
    return 0


# --- other commands -------------------------------------------------------------

def cmd_report(args) -> int:
    from .report import write_report
    index = write_report(ROOT, ROOT / "build" / "report")
    target = index
    if args.chip:
        target = index.parent / f"{args.chip.lower()}.html"
        if not target.exists():
            chips = sorted(q.stem.upper() for q in index.parent.glob("*.html") if q.name != "index.html")
            print(f"No register map for {args.chip.upper()} yet. Extracted chips: {', '.join(chips)}.\n"
                  f"To add it: save its datasheet as datasheets/{args.chip.lower()}.pdf, then run "
                  f"d2d build datasheets/{args.chip.lower()}.pdf")
            return 1
    print(f"Wrote {index}")
    if not args.no_open:
        import webbrowser
        webbrowser.open(target.as_uri())
    return 0


def cmd_bench(_args) -> int:
    return run([PY, "scripts/benchmark.py"])[0]


def cmd_list(_args) -> int:
    for p in sorted((ROOT / "ir").glob("*.json")):
        if p.name.endswith(".report.json"):
            continue
        ir = json.loads(p.read_text(encoding="utf-8"))
        spec = "spec" if (ROOT / "drivers" / p.name).exists() else "no spec yet"
        print(f"  {ir['chip']:10s} {ir.get('vendor', ''):20s} {len(ir['registers']):3d} registers  "
              f"{'/'.join(ir['bus']['protocols']).upper():8s} {spec}")
    return 0


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(prog="d2d", description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = ap.add_subparsers(dest="cmd")
    sub.add_parser("doctor", help="check your setup")
    b = sub.add_parser("build", help="datasheet PDF or chip name -> verified driver and bitstream")
    b.add_argument("target", help="a datasheet PDF, or a chip name with an existing ir/<chip>.json")
    b.add_argument("--chip", help="chip name, if the PDF file name isn't it")
    b.add_argument("--bus", choices=["i2c", "spi"], help="bus for a newly drafted spec (default: I2C if available)")
    b.add_argument("--re-extract", action="store_true", help="call Claude again even if ir/<chip>.json exists")
    b.add_argument("--no-bitstream", action="store_true", help="stop after simulation")
    r = sub.add_parser("report", help="HTML register maps with datasheet quotes")
    r.add_argument("chip", nargs="?", help="open this chip's page instead of the list, e.g. lis3dh")
    r.add_argument("--no-open", action="store_true", help="don't open a browser")
    sub.add_parser("bench", help="accuracy table for every chip with a reference")
    sub.add_parser("list", help="chips with an extracted register map")
    args = ap.parse_args(argv)
    if args.cmd is None:
        ap.print_help()
        return 0
    return {"doctor": cmd_doctor, "build": cmd_build, "report": cmd_report,
            "bench": cmd_bench, "list": cmd_list}[args.cmd](args)


if __name__ == "__main__":
    sys.exit(main())
