"""Tests for the HTML report data (no browser needed)."""

from __future__ import annotations

import json
from pathlib import Path

import pytest

from d2d.report import DATA_OPEN, TEMPLATE, collect, render, write_report

ROOT = Path(__file__).resolve().parent.parent


@pytest.fixture(scope="module")
def chips(tmp_path_factory):
    return {c["chip"]: c for c in collect(ROOT, tmp_path_factory.mktemp("report"))}


def embedded(page: str) -> dict:
    start = page.index(DATA_OPEN) + len(DATA_OPEN)
    return json.loads(page[start:page.index("</script>", start)])


def test_every_extracted_chip_is_in_the_report(chips):
    irs = {p.stem.upper() for p in (ROOT / "ir").glob("*.json") if not p.name.endswith(".report.json")}
    assert set(chips) == irs


def test_quote_counts_match_extraction_report(chips):
    for name, c in chips.items():
        rep = json.loads((ROOT / "ir" / f"{name.lower()}.report.json").read_text(encoding="utf-8"))
        q = rep["quotes"]
        assert c["quotes"] == {"ok": q["exact"] + q["moved"], "total": sum(q.values())}


def test_driver_values_and_usage(chips):
    cfg = next(r for r in chips["TMP117"]["registers"] if r["name"] == "Configuration")
    assert cfg["driver_value"] == "0x0220" and cfg["used"] == ["write"]
    temp = next(r for r in chips["TMP117"]["registers"] if r["name"] == "Temp_Result")
    assert temp["used"] == ["read"] and temp["usage"] == ["Read every 1000 ms"]
    meas = next(r for r in chips["BME280"]["registers"] if r["name"] == "ctrl_meas")
    assert meas["driver_value"] == "0x27"


def test_issues_are_attached_with_plain_text(chips):
    for c in chips.values():
        regs = c["registers"]
        all_issues = c["issues"] + [i for r in regs for i in r["issues"] + [j for f in r["fields"] for j in f["issues"]]]
        assert all(i["kind"] in {"quote-missing", "quote-partial", "quote-moved", "note", "rule", "reference"}
                   and i["text"] for i in all_issues)
    bme = {r["name"]: r for r in chips["BME280"]["registers"]}
    assert any(i["kind"] == "note" for i in bme["hum_lsb"]["issues"])   # the Table 31 naming conflict


def test_page_embeds_data_safely(tmp_path):
    data = {"chips": [{"chip": "X", "registers": [], "notes": ["</script><b>"]}]}
    page = render(data)
    assert embedded(page) == data
    assert page.count("</script>") == TEMPLATE.read_text(encoding="utf-8").count("</script>")


def test_write_report_files(tmp_path):
    index = write_report(ROOT, tmp_path)
    data = embedded(index.read_text(encoding="utf-8"))
    assert "initial" not in data and not data.get("sample")
    tmp = embedded((tmp_path / "tmp117.html").read_text(encoding="utf-8"))
    assert tmp["initial"] == "TMP117"


def test_template_sample_data_is_valid():
    sample = embedded(TEMPLATE.read_text(encoding="utf-8"))
    assert sample["sample"] is True
    regs = sample["chips"][0]["registers"]
    assert any(r["fields"] and r["driver_value"] for r in regs)          # a config register with a driver value
    assert any(r["access"] == "ro" for r in regs)                        # and a read-only one
