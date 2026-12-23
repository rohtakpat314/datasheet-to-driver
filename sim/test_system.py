"""End-to-end: program ROM -> sequencer -> I2C -> BME280 model, then the UART
text through the host decoder, checked against Bosch's worked example."""

from __future__ import annotations

import sys
from pathlib import Path

import cocotb
from cocotb.clock import Clock
from cocotb.triggers import ClockCycles, Timer

import bme280_model as bme
from bme280_model import BME280Model
from uart_rx import UartRx

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "host"))
from bme280_decode import Calibration, Decoder, compensate_h, compensate_p, compensate_t  # noqa: E402

CLK_PERIOD_NS = 84  # ~12 MHz; a whole number of ns keeps the clock exact
BAUD = 1e9 / (12 * CLK_PERIOD_NS)  # tb_system: 12 clocks per UART bit


async def setup(dut, model_address: int):
    Clock(dut.clk, CLK_PERIOD_NS, unit="ns").start()
    model = BME280Model(dut.scl, dut.sda, dut.s_scl_oe, dut.s_sda_oe, address=model_address)
    rx = UartRx(dut.uart_tx, BAUD)
    dut.rst.value = 1
    await ClockCycles(dut.clk, 10)
    dut.rst.value = 0
    model.start()
    rx.start()
    return model, rx


async def wait_for(rx: UartRx, predicate, timeout_ms: float) -> None:
    waited = 0.0
    while not predicate(rx.lines):
        await Timer(100, unit="us")
        waited += 0.1
        assert waited < timeout_ms, f"timed out; got {len(rx.lines)} lines: {rx.lines[-5:]}"


@cocotb.test()
async def test_bring_up_and_readings(dut):
    """Writes config, reads ID and calibration, then streams raw data every loop."""
    model, rx = await setup(dut, model_address=0x76)
    await wait_for(rx, lambda lines: sum(l.startswith("FE=") for l in lines) >= 2, timeout_ms=40)

    lines = rx.lines
    assert rx.framing_errors == 0
    assert not any(l.endswith("!") for l in lines), "unexpected NACK"
    assert lines[:3] == ["F2<01", "F4<27", "D0=60"], lines[:3]

    # Calibration dump: 0x88..0xA1 then 0xE1..0xE7, values straight from the model.
    cal_addrs = list(range(0x88, 0xA2)) + list(range(0xE1, 0xE8))
    expected = [f"{a:02X}={bme.CAL_REGS[a]:02X}" for a in cal_addrs]
    assert lines[3:3 + len(cal_addrs)] == expected

    # Two passes of the raw data block.
    raw = [f"{0xF7 + i:02X}={v:02X}" for i, v in enumerate(bme.RAW_DATA)]
    start = 3 + len(cal_addrs)
    assert lines[start:start + 8] == raw
    assert lines[start + 8:start + 16] == raw

    # The sensor received the configuration.
    assert model.regs[bme.CTRL_HUM] == 0x01
    assert model.regs[bme.CTRL_MEAS] == 0x27
    assert int(dut.err_seen.value) == 0

    # Host decoding of the captured text matches the reference.
    dec = Decoder()
    readings = [r for r in (dec.feed(l) for l in lines) if r]
    assert dec.chip_id == 0x60
    assert len(readings) >= 2
    r = readings[0]
    assert r.temperature_c == 25.08
    assert abs(r.pressure_pa - 100653.27) < 0.05

    cal = Calibration(**bme.CALIBRATION)
    _, t_fine = compensate_t(519888, cal)
    assert abs(r.pressure_pa - compensate_p(415148, t_fine, cal)) < 1e-9
    assert abs(r.humidity_pct - compensate_h(0x669C, t_fine, cal)) < 1e-9
    assert 0.0 < r.humidity_pct < 100.0
    dut._log.info(f"decoded: {r.temperature_c:.2f} C, {r.pressure_pa / 100:.2f} hPa, {r.humidity_pct:.1f} %RH")


@cocotb.test()
async def test_missing_sensor(dut):
    """With nothing at 0x76 every access prints a NACK line and err_seen latches."""
    _, rx = await setup(dut, model_address=0x77)
    await wait_for(rx, lambda lines: len(lines) >= 4, timeout_ms=10)
    assert rx.lines[:4] == ["F2!", "F4!", "D0!", "88!"], rx.lines[:4]
    assert int(dut.err_seen.value) == 1
