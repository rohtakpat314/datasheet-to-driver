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

ROM_LINE = re.compile(r"(\d+'d\d+|default):\s*op = \{(\w\w), (B8|B16), 8'h([0-9A-Fa-f]{2}), "
                      r"16'([dh])([0-9A-Fa-f]+)\}")


def rom_ops(sv: str) -> list[tuple[str, bool, int, int]]:
    """(kind, wide, addr, arg) for each ROM entry, the default (JUMP) last."""
    out = []
    for _, kind, size, addr, base, arg in ROM_LINE.findall(sv):
        out.append((kind, size == "B16", int(addr, 16), int(arg, 16 if base == "h" else 10)))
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
    hand = rom_ops(HAND_ROM.read_text(encoding="utf-8"))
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
    assert waits == [500, 1]                            # 2000 ms = 500 units, then the 4 ms period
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
    spec = DriverSpec(chip="BME280", ir="x", bus="i2c", init=[WaitStep(wait_ms=4)] * 300)
    with pytest.raises(RegMapError, match="sequencer holds 256"):
        compile_program(spec, bme)


def test_long_program_fits_256_steps(bme):
    spec = DriverSpec(chip="BME280", ir="x", bus="i2c", init=[WaitStep(wait_ms=4)] * 200)
    assert len(compile_program(spec, bme).ops) == 202   # 200 waits, the 1 s period, the jump


# --- SPI bus parameters --------------------------------------------------------

from gen.spi_bus import generate_system, spi_bus  # noqa: E402

ADXL_IR = ROOT / "ir" / "adxl345.json"


@pytest.fixture(scope="module")
def adxl() -> RegMap:
    return RegMap.load(ADXL_IR)


def test_adxl345_spi_layout(adxl):
    sb = spi_bus(adxl)
    assert (sb.cpol, sb.cpha) == (1, 1)            # mode 3 only
    assert (sb.read_flag, sb.write_flag) == (0x80, 0x00)
    assert sb.addr_mask == 0x3F                     # bit 6 is the multi-byte bit
    assert sb.spi_hz == 1_000_000 and sb.max_hz == 5_000_000


def test_bme280_spi_layout(bme):
    sb = spi_bus(bme)
    assert sb.mode == 3 and sb.addr_mask == 0x7F    # 7 address bits, bit 7 = read


@pytest.mark.parametrize("kwargs, msg", [
    ({"mode": 0}, "not supported"),
    ({"spi_hz": 6_000_000}, "above the datasheet maximum"),
])
def test_spi_settings_outside_datasheet_rejected(adxl, kwargs, msg):
    with pytest.raises(RegMapError, match=msg):
        spi_bus(adxl, **kwargs)


def test_spi_read_low_polarity():
    ir = RegMap.load(ADXL_IR).ir.model_copy(deep=True)
    ir.bus.spi_read_is_one = False
    sb = spi_bus(RegMap(ir))
    assert (sb.read_flag, sb.write_flag) == (0x00, 0x80)


def test_i2c_only_chip_has_no_spi(adxl):
    ir = adxl.ir.model_copy(deep=True)
    ir.bus.protocols = [p for p in ir.bus.protocols if p.value == "i2c"]
    with pytest.raises(RegMapError, match="no SPI"):
        spi_bus(RegMap(ir))


def test_system_wrapper_parameters(adxl):
    sv = generate_system(adxl, spi_bus(adxl, spi_hz=5_000_000))
    for text in ("module adxl345_system", "SPI_HZ    = 5000000", ".CPOL      (1'b1)",
                 ".READ_FLAG (8'h80)", ".ADDR_MASK (8'h3F)"):
        assert text in sv


def test_adxl345_bring_up_values(adxl):
    assert adxl.encode("BW_RATE", {"Rate": "0b1010"}) == 0x0A
    assert adxl.encode("DATA_FORMAT", {"FULL_RES": 1, "Range": "0b11"}) == 0x0B
    assert adxl.encode("POWER_CTL", {"Measure": 1}) == 0x08


def test_all_checked_in_drivers_up_to_date(tmp_path):
    for spec in sorted((ROOT / "drivers").glob("*.json")):
        for path in build(spec, tmp_path):
            committed = ROOT / "generated" / path.parent.name / path.name
            assert committed.read_bytes() == path.read_bytes(), f"{committed} is stale: run python -m gen"


# --- drafted specs ----------------------------------------------------------------

from gen.draft import draft_spec  # noqa: E402


@pytest.mark.parametrize("chip, ident, first, last", [
    ("lis3dh", "WHO_AM_I", "OUT_X_L", "OUT_Z_H"),
    ("adxl345", "DEVID", "DATAX0", "DATAZ1"),
    ("bme280", "id", "press_msb", "hum_lsb"),
    ("mcp23017", None, "GPIOA", "GPIOB"),
    ("tmp117", "Device_ID", "Temp_Result", "Temp_Result"),
])
def test_draft_reads_id_and_data_block(chip, ident, first, last):
    spec = draft_spec(RegMap.load(ROOT / "ir" / f"{chip}.json"), f"../ir/{chip}.json")
    assert [s["read"] for s in spec["init"]] == ([ident] if ident else [])
    want = [{"read": first, "through": last}] if first != last else [{"read": first}]
    assert spec["loop"] == want
    assert spec["i2c_address"] and "_todo" in spec
    rm = RegMap.load(ROOT / "ir" / f"{chip}.json")
    compile_program(DriverSpec.model_validate(spec), rm)  # drafts compile as they are


# --- 16-bit registers -----------------------------------------------------------

TMP_IR = ROOT / "ir" / "tmp117.json"


@pytest.fixture(scope="module")
def tmp() -> RegMap:
    return RegMap.load(TMP_IR)


def tmp_spec(*steps) -> DriverSpec:
    return DriverSpec(chip="TMP117", ir="x", bus="i2c", i2c_address="0x48", init=list(steps))


def test_16_bit_reads_are_wide_ops(tmp):
    ops = compile_program(tmp_spec(ReadStep(read="Temp_Result"), ReadStep(read="Temp_Result", through="TLow_Limit")),
                          tmp).ops
    reads = [(o.addr, o.arg, o.wide) for o in ops if o.kind == "RD"]
    assert reads == [(0x00, 1, True), (0x00, 4, True)]


def test_16_bit_write_packs_fields_across_both_bytes(tmp):
    # MOD[11:10] = 0b01 (shutdown), CONV[9:7] = 0b100, AVG[6:5] = 0b01
    ops = compile_program(tmp_spec(WriteStep(write="Configuration", fields={"MOD": 1, "CONV": 4, "AVG": 1})), tmp).ops
    wr = next(o for o in ops if o.kind == "WR")
    assert (wr.addr, wr.arg, wr.wide) == (0x01, 0x0620, True)
    assert "16'h0620" in gen_sv(compile_program(tmp_spec(WriteStep(write="Configuration", value="0x0620")), tmp))


def test_16_bit_value_range_checked(tmp):
    with pytest.raises(RegMapError, match="does not fit in 16 bits"):
        compile_program(tmp_spec(WriteStep(write="THigh_Limit", value=0x10000)), tmp)
    with pytest.raises(RegMapError, match="read-only"):
        compile_program(tmp_spec(WriteStep(write="Temp_Result", value=1)), tmp)


def test_mixed_width_read_rejected(tmp):
    mixed = tmp.ir.model_copy(deep=True)
    reg = next(r for r in mixed.registers if r.name == "TLow_Limit")
    reg.width, reg.fields, reg.reset = 8, [], None
    spec = tmp_spec(ReadStep(read="Temp_Result", through="TLow_Limit"))
    with pytest.raises(RegMapError, match="mixes 8-bit and 16-bit"):
        compile_program(spec, RegMap(mixed, strict=False))


def test_lsb_first_chips_get_swapped_write_bytes(tmp):
    lsb = tmp.ir.model_copy(deep=True)
    lsb.bus.byte_order = "lsb_first"
    ops = compile_program(tmp_spec(WriteStep(write="THigh_Limit", value="0x1234")), RegMap(lsb)).ops
    assert next(o for o in ops if o.kind == "WR").arg == 0x3412


def test_32_bit_registers_explained(tmp):
    wide = tmp.ir.model_copy(deep=True)
    reg = next(r for r in wide.registers if r.name == "THigh_Limit")
    reg.width, reg.fields, reg.reset = 32, [], None
    with pytest.raises(RegMapError, match="8- and 16-bit registers"):
        compile_program(tmp_spec(ReadStep(read="THigh_Limit")), RegMap(wide, strict=False))


# --- malformed input and determinism ----------------------------------------------

@pytest.mark.parametrize("text, msg", [
    ("{not json", "not valid JSON"),
    ('{"chip": "BME280", "ir": "x.json"}', "bus: Field required"),
    ('{"chip": "BME280", "ir": "x.json", "bus": "uart"}', "bus: Input should be 'i2c' or 'spi'"),
    ('{"chip": "BME280", "ir": "x.json", "bus": "i2c", "init": [{"wait_ms": "soon"}]}', "init.0"),
])
def test_malformed_spec_gives_one_line(tmp_path, text, msg):
    spec = tmp_path / "bad.json"
    spec.write_text(text, encoding="utf-8")
    with pytest.raises(RegMapError, match=re.escape(msg)) as e:
        DriverSpec.load(spec)
    assert "\n" not in str(e.value) and "bad.json" in str(e.value)


def test_missing_spec_and_ir_explained(tmp_path):
    with pytest.raises(RegMapError, match="driver spec .* not found"):
        DriverSpec.load(tmp_path / "nope.json")
    spec = tmp_path / "x.json"
    spec.write_text('{"chip": "X", "ir": "missing.json", "bus": "i2c"}', encoding="utf-8")
    with pytest.raises(RegMapError, match="register map .* not found"):
        build(spec, tmp_path / "out")


def test_cli_reports_bad_spec_without_traceback(tmp_path):
    import subprocess
    import sys
    spec = tmp_path / "bad.json"
    spec.write_text("{not json", encoding="utf-8")
    r = subprocess.run([sys.executable, "-m", "gen", str(spec), "--out", str(tmp_path)],
                       capture_output=True, text=True, cwd=ROOT)
    assert r.returncode == 1
    assert "not valid JSON" in r.stdout and "Traceback" not in r.stdout + r.stderr


def test_generation_is_deterministic(tmp_path):
    for spec in sorted((ROOT / "drivers").glob("*.json")):
        a = {p.name: p.read_bytes() for p in build(spec, tmp_path / "a")}
        b = {p.name: p.read_bytes() for p in build(spec, tmp_path / "b")}
        assert a == b, f"{spec.name}: two runs differ"


def test_two_byte_spi_command_rejected(adxl):
    wide = adxl.ir.model_copy(deep=True)
    wide.bus.spi_read_bit, wide.bus.spi_multibyte_bit, wide.bus.spi_address_bits = 15, None, 14
    with pytest.raises(RegMapError, match="wider than one byte"):
        spi_bus(RegMap(wide, strict=False))
