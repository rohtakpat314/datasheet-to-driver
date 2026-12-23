"""Offline tests for the extraction pipeline (no API calls)."""

from __future__ import annotations

import copy
from pathlib import Path
from types import SimpleNamespace

import pytest

from extract.extractor import MODEL, ExtractionError, extract_register_map
from extract.ir import Access, Bus, FieldDef, Protocol, Register, RegisterMap, Source, check_ir
from extract.pdf_pages import Page, candidate_pages
from extract.provenance import summarize, verify_sources
from extract.score import load_reference, score

ROOT = Path(__file__).resolve().parent.parent
REFS = ROOT / "references"


def ir_from_reference(ref: dict, page: int = 3) -> RegisterMap:
    """A perfect extraction of a reference, with quotes that exist on `page`."""
    regs = []
    for r in ref["registers"]:
        fields = [
            FieldDef(name=f["name"], msb=f["msb"], lsb=f["lsb"], access=Access(r["access"]),
                     description="", source=Source(page=page, quote=f"{f['name']} bits {f['msb']}:{f['lsb']}"))
            for f in r.get("fields", [])
        ]
        regs.append(Register(
            name=r["name"], address=r["address"], width=8, access=Access(r["access"]),
            reset=r.get("reset"), description="", fields=fields,
            source=Source(page=page, quote=f"{r['address']} {r['name']} reset {r.get('reset')}"),
        ))
    b = ref["bus"]
    bus = Bus(
        protocols=[Protocol(p) for p in b["protocols"]], i2c_addresses=b.get("i2c_addresses", []),
        spi_modes=b.get("spi_modes", []), spi_max_hz=b.get("spi_max_hz"), spi_read_bit=b.get("spi_read_bit"),
        spi_read_is_one=b.get("spi_read_is_one"), spi_multibyte_bit=b.get("spi_multibyte_bit"),
        source=Source(page=page, quote="serial interface"),
    )
    return RegisterMap(chip=ref["chip"], vendor="", bus=bus, registers=regs)


def page_text_for(ir: RegisterMap) -> str:
    """Simulate messy PDF table text: odd spacing, line breaks, symbols."""
    lines = ["Serial  Interface"]
    for reg in ir.registers:
        lines.append(f"{reg.address}   {reg.name}\nreset   {reg.reset}")
        for f in reg.fields:
            lines.append(f"{f.name}  bits  {f.msb} : {f.lsb}")
    return "\n".join(lines)


@pytest.fixture(params=["bme280.json", "adxl345.json"])
def ref(request) -> dict:
    return load_reference(REFS / request.param)


# --- IR rules --------------------------------------------------------------

def test_reference_irs_pass_rules(ref):
    assert check_ir(ir_from_reference(ref)) == []


def test_rules_catch_common_mistakes(ref):
    ir = ir_from_reference(ref)
    reg = next(r for r in ir.registers if r.fields)
    reg.fields[0].msb, reg.fields[0].lsb = 9, 8            # outside an 8-bit register
    reg.reset = "0x1FF"                                    # does not fit
    ir.registers[1].address = ir.registers[0].address      # duplicate address
    ir.bus.i2c_addresses = ["0xEC"]                        # 8-bit address given as 7-bit
    problems = "\n".join(check_ir(ir))
    assert "outside 8-bit register" in problems
    assert "does not fit" in problems
    assert "also used by" in problems
    assert "wider than 7 bits" in problems


def test_rules_catch_overlapping_fields():
    ref = load_reference(REFS / "bme280.json")
    ir = ir_from_reference(ref)
    ctrl = next(r for r in ir.registers if r.name == "ctrl_meas")
    ctrl.fields[1].msb = 5                                  # osrs_p [5:2] overlaps osrs_t [7:5]
    assert any("overlap" in p for p in check_ir(ir))


# --- page selection ----------------------------------------------------------

def test_candidate_pages_pick_register_map_and_neighbours():
    pages = [Page(n, "Introduction and features. Supply voltage 1.8 V.") for n in range(1, 41)]
    pages[26].text = "Register map\n" + "\n".join(f"0x{a:02X} reg{a} reset value 0x00 bit" for a in range(0x20, 0x40))
    pages[7].text = "I2C interface: the slave address is 0x76. SPI mode, CPOL and CPHA."
    chosen = candidate_pages(pages)
    assert 27 in chosen and 28 in chosen and 26 in chosen   # map page plus neighbours
    assert 8 in chosen                                      # interface page
    assert 1 not in chosen and 40 not in chosen


def test_candidate_pages_include_bus_timing_table():
    # Like BME280 page 37: the max SPI clock sits in a timing table with no
    # register content at all.
    pages = [Page(n, "Typical performance characteristics.") for n in range(1, 21)]
    pages[14].text = ("SPI timings\nTable 34: SPI timings\nParameter Symbol Condition Min Typ Max Unit\n"
                      "SPI clock input frequency F_spi 0 10 MHz\nSCK low pulse T_low_sck 20 ns")
    assert 15 in candidate_pages(pages)


def test_candidate_pages_fill_one_page_gaps():
    # Like the BME280 datasheet: the field table for a register sits on a page
    # whose own score is low, between two chosen pages.
    pages = [Page(n, "General description.") for n in range(1, 21)]
    pages[9].text = "Register map " + " ".join(f"0x{a:02X} reset value" for a in range(16))
    pages[11].text = "Register map " + " ".join(f"0x{a:02X} reset value" for a in range(16, 32))
    pages[12].text = "Name Description mode[1:0] Controls the sensor mode."
    chosen = candidate_pages(pages)
    assert 12 in chosen and 13 in chosen


# --- provenance --------------------------------------------------------------

def test_quotes_found_despite_pdf_spacing(ref):
    ir = ir_from_reference(ref, page=3)
    pages = [Page(1, "cover"), Page(2, "features"), Page(3, page_text_for(ir))]
    checks = verify_sources(ir, pages)
    assert summarize(checks)["missing"] == 0
    assert all(c.found_page == 3 for c in checks)


def test_wrong_page_is_corrected_and_invented_quote_flagged():
    ref = load_reference(REFS / "adxl345.json")
    ir = ir_from_reference(ref, page=5)                     # model claims page 5
    pages = [Page(5, "unrelated"), Page(9, page_text_for(ir))]
    ir.registers[0].source.quote = "DEVID holds the fixed device ID code 0x42"
    checks = {c.path: c for c in verify_sources(ir, pages)}
    assert checks["THRESH_TAP"].status == "moved"
    assert ir.registers[1].source.page == 9                 # corrected in place
    assert checks["DEVID"].status == "missing"


# --- scoring -----------------------------------------------------------------

def test_perfect_extraction_scores_100(ref):
    sc = score(ir_from_reference(ref), ref)
    assert sc.accuracy == 1.0, sc.mismatches
    assert sc.total > 40


def test_errors_lower_the_score(ref):
    ir = ir_from_reference(ref)
    ir.registers.pop()                                      # drop one register
    reg = next(r for r in ir.registers if r.fields)
    reg.fields[0].lsb += 1                                  # wrong bit range
    ir.registers[0].reset = "0x55"                          # wrong reset
    ir.registers.append(Register(name="calib00", address="0x88", width=8, access=Access.ro, reset=None,
                                 description="", source=Source(quote="calib")))
    sc = score(ir, ref)
    assert sc.accuracy < 1.0
    assert sum("missing" in m for m in sc.mismatches) >= 1
    assert any("bits" in m for m in sc.mismatches)
    assert any("reset 0x55" in m for m in sc.mismatches)
    assert sc.extra_registers == ["calib00 @ 0x88"]


def test_case_and_underscores_ignored_in_names():
    ref = load_reference(REFS / "adxl345.json")
    ir = ir_from_reference(ref)
    ir.registers[0].name = "devid"
    assert score(ir, ref).accuracy == 1.0


# --- extractor request and error handling (fake client) ----------------------

class FakeStream:
    def __init__(self, message):
        self.message = message

    def __enter__(self):
        return self

    def __exit__(self, *exc):
        return False

    def get_final_message(self):
        return self.message


class FakeClient:
    def __init__(self, message):
        self.calls = []
        self.beta = SimpleNamespace(messages=SimpleNamespace(stream=self._stream))
        self._message = message

    def _stream(self, **kwargs):
        self.calls.append(kwargs)
        return FakeStream(self._message)


def fake_message(parsed, stop_reason="end_turn"):
    return SimpleNamespace(
        parsed_output=parsed, stop_reason=stop_reason, stop_details=None, model=MODEL,
        usage=SimpleNamespace(input_tokens=1000, output_tokens=500), _request_id="req_test",
    )


def test_extractor_request_shape():
    ir = ir_from_reference(load_reference(REFS / "bme280.json"))
    client = FakeClient(fake_message(ir))
    result = extract_register_map(b"%PDF-1.7 fake", "BME280", [12, 27, 28], client=client)
    assert result.ir is ir and result.input_tokens == 1000
    call = client.calls[0]
    assert call["model"] == "claude-opus-5-5"
    assert call["output_format"] is RegisterMap
    assert call["fallbacks"] == "default"
    assert "server-side-fallback-2026-07-01" in call["betas"]
    doc, text = call["messages"][0]["content"]
    assert doc["type"] == "document" and doc["source"]["media_type"] == "application/pdf"
    assert "12, 27, 28" in text["text"] and "BME280" in text["text"]


@pytest.mark.parametrize("stop_reason, parsed, msg", [
    ("refusal", None, "declined"),
    ("max_tokens", None, "max_tokens"),
    ("end_turn", None, "no parsable"),
])
def test_extractor_errors(stop_reason, parsed, msg):
    client = FakeClient(fake_message(parsed, stop_reason))
    with pytest.raises(ExtractionError, match=msg):
        extract_register_map(b"%PDF", "X", [1], client=client)


def test_schema_is_json_serializable():
    schema = RegisterMap.model_json_schema()
    assert "registers" in schema["properties"]
    copy.deepcopy(schema)
