"""Tests for the generators (no simulator needed)."""

from __future__ import annotations

import re
from pathlib import Path

import pytest

from gen.c_header import generate as gen_header
from gen.regmap import RegMap, RegMapError, parse_value

ROOT = Path(__file__).resolve().parent.parent
BME_IR = ROOT / "ir" / "bme280.json"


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
