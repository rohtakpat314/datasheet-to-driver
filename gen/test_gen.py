"""Tests for the generators (no simulator needed)."""

from __future__ import annotations

import re
from pathlib import Path

import pytest

from gen.__main__ import build
from gen.c_header import generate as gen_header
from gen.driver import DriverSpec, ReadStep, WaitStep, WriteStep, compile_program
from gen.regmap import RegMap, RegMapError, parse_value
from gen.sv_program import generate as gen_sv

ROOT = Path(__file__).resolve().parent.parent
BME_IR = ROOT / "ir" / "bme280.json"
BME_SPEC = ROOT / "drivers" / "bme280.json"
HAND_ROM = ROOT / "rtl" / "programs" / "bme280_program.sv"

ROM_LINE = re.compile(r"(\d+'d\d+|default):\s*op = \{(\w\w), 8'h([0-9A-Fa-f]{2}), 8'([dh])([0-9A-Fa-f]+)\}")


def rom_ops(sv: str) -> list[tuple[str, int, int]]:
    """(kind, addr, arg) for each ROM entry, the default (JUMP) last."""
    out = []
    for _, kind, addr, base, arg in ROM_LINE.findall(sv):
        out.append((kind, int(addr, 16), int(arg, 16 if base == "h" else 10)))
    return out


def bme_spec() -> DriverSpec:
    return DriverSpec.load(BME_SPEC)


@pytest.fixture(scope="module")
def bme() -> RegMap:
    return RegMap.load(BME_IR)


# --- register map lookups ----------------------------------------------------

def test_lookup_ignores_case_and_punctuation(bme):
    assert bme.addr("CTRL_MEAS") == bme.addr("ctrl-meas") == 0xF4


def test_encode_matches_hand_written_bring_up(bme):
    assert bme.encode("ctrl_hum", {"osrs_h": 1}) == 0x01
    assert bme.encode("ctrl_meas", {"osrs_t": 1, "osrs_p": 1, "mode": "0b11"}) == 0x27


@pytest.mark.parametrize("call, msg", [
    (lambda m: m.reg("ctrl_foo"), "no register"),
    (lambda m: m.field("ctrl_meas", "osrs_x"), "no field"),
    (lambda m: m.encode("ctrl_meas", {"mode": 4}), "does not fit"),
    (lambda m: m.encode("id", {"chip_id": 1}), "read-only"),
])
def test_bad_lookups_fail_loudly(bme, call, msg):
    with pytest.raises(RegMapError, match=msg):
        call(bme)


def test_ir_that_breaks_rules_is_rejected(bme):
    bad = bme.ir.model_copy(deep=True)
    bad.registers[1].address = bad.registers[0].address
    with pytest.raises(RegMapError, match="rule checks"):
        RegMap(bad)


@pytest.mark.parametrize("text, value", [(3, 3), ("3", 3), ("0x1F", 31), ("0b101", 5)])
def test_parse_value(text, value):
    assert parse_value(text) == value


# --- C header ----------------------------------------------------------------

def test_header_defines(bme):
    h = gen_header(bme)
    assert "#define BME280_CTRL_MEAS_ADDR 0xF4u" in h
    assert "#define BME280_CTRL_MEAS_OSRS_T_MASK 0xE0u" in h
    assert "#define BME280_CTRL_MEAS_MODE_POS 0u" in h
    assert "#define BME280_ID_RESET 0x60u" in h
    assert "#define BME280_PRESS_XLSB_PRESS_XLSB_MASK 0xF0u" in h   # partial-width field kept


def test_header_is_well_formed(bme):
    h = gen_header(bme)
    names = re.findall(r"#define (\w+)", h)
    assert len(names) == len(set(names)), "duplicate macro names"
    assert h.count("#ifndef") == h.count("#endif") == 1
    assert all(re.fullmatch(r"[A-Z_][A-Z0-9_]*", n) for n in names)


# --- program compiler ---------------------------------------------------------

def test_generated_rom_matches_hand_written(bme):
    """The headline check: the ROM generated from the AI-extracted IR is the
    same program as the one written by hand in phase 1."""
    generated = rom_ops(gen_sv(compile_program(bme_spec(), bme)))
    hand = rom_ops(HAND_ROM.read_text())
    assert len(hand) == 9
    assert generated == hand


def test_checked_in_output_is_up_to_date(tmp_path):
    for path in build(BME_SPEC, tmp_path):
        committed = ROOT / "generated" / path.parent.name / path.name
        assert committed.read_bytes() == path.read_bytes(), f"{committed} is stale: run python -m gen"


def test_long_reads_and_waits_are_split(bme):
    spec = DriverSpec(chip="BME280", ir="x", bus="i2c", startup_ms=2000,
                      init=[ReadStep(read="calib00..calib25", count=300)], period_ms=4)
    ops = compile_program(spec, bme).ops
    waits = [o.arg for o in ops if o.kind == "WT"]
    assert waits == [255, 245, 1]                       # 2000 ms = 500 units, then the 4 ms period
    assert [(o.addr, o.arg) for o in ops if o.kind == "RD"] == [(0x88, 255), (0x88 + 255, 45)]


def test_jump_targets_loop_start(bme):
    prog = compile_program(bme_spec(), bme)
    assert prog.ops[-1].kind == "JP" and prog.ops[-1].arg == prog.loop_start
    assert prog.ops[prog.loop_start].kind == "RD"


@pytest.mark.parametrize("step, msg", [
    (WriteStep(write="id", fields={"chip_id": 1}), "read-only"),
    (WriteStep(write="ctrl_meas", fields={"mode": 1}, value=3), "not both"),
    (ReadStep(read="hum_lsb", through="press_msb"), "before start"),
    (ReadStep(read="press_msb", count=2, through="hum_lsb"), "not both"),
    (ReadStep(read="no_such_reg"), "no register"),
])
def test_bad_steps_rejected(bme, step, msg):
    spec = DriverSpec(chip="BME280", ir="x", bus="i2c", init=[step])
    with pytest.raises(RegMapError, match=msg):
        compile_program(spec, bme)


def test_wrong_i2c_address_rejected(bme):
    spec = DriverSpec(chip="BME280", ir="x", bus="i2c", i2c_address="0x50")
    with pytest.raises(RegMapError, match="not one the datasheet lists"):
        compile_program(spec, bme)


def test_program_too_long_for_rom(bme):
    spec = DriverSpec(chip="BME280", ir="x", bus="i2c", init=[WaitStep(wait_ms=4)] * 40)
    with pytest.raises(RegMapError, match="ROM holds"):
        compile_program(spec, bme)
