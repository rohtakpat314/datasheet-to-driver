"""Generated driver, end to end: generated ROM -> sequencer -> I2C -> a chip
model built from the same IR. The expected bus traffic is derived from the
driver spec, so this test works for any chip with a spec and an IR.

Environment: GEN_SPEC = path to drivers/<chip>.json
"""

from __future__ import annotations

import os
import sys
from pathlib import Path

import cocotb
from cocotb.clock import Clock
from cocotb.triggers import ClockCycles, Timer

from ir_chip_model import IRChipModel, IRSPIChipModel
from uart_rx import UartRx

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
from gen.driver import DriverSpec, compile_program  # noqa: E402
from gen.regmap import RegMap  # noqa: E402
from gen.spi_bus import spi_bus  # noqa: E402

CLK_PERIOD_NS = 84
BAUD = 1e9 / (12 * CLK_PERIOD_NS)


def load():
    spec_path = Path(os.environ["GEN_SPEC"])
    spec = DriverSpec.load(spec_path)
    ir_path = spec.ir_path(spec_path)
    return spec, ir_path, compile_program(spec, RegMap.load(ir_path))


def sample_data(chip: str) -> dict[int, int]:
    """Realistic register contents where a decoder exists to check them."""
    if chip.upper() == "BME280":
        import bme280_model as bme
        data = dict(bme.CAL_REGS)
        data.update({0xF7 + i: v for i, v in enumerate(bme.RAW_DATA)})
        return data
    if chip.upper() == "ADXL345":
        import adxl345_model as adxl
        return {adxl.DATAX0 + i: v for i, v in enumerate(adxl.RAW_DATA)}
    if chip.upper() == "TMP117":
        return {0x00: 0x0C80}          # Temp_Result: 3200 x 7.8125 mC = 25.000 C
    return {}


def expected_lines(prog, model: IRChipModel, loops: int) -> list[str]:
    """What the sequencer should print, given what the model will return.
    16-bit values print as four digits, in bus byte order (first byte high)."""
    def wire(v: int) -> int:
        return ((v & 0xFF) << 8 | v >> 8) if model.lsb_first else v

    def lines(ops):
        out = []
        for op in ops:
            digits = 4 if op.wide else 2
            if op.kind == "WR":
                out.append(f"{op.addr:02X}<{op.arg:0{digits}X}")
            elif op.kind == "RD":
                for i in range(op.arg):
                    v = model.read_reg(op.addr + i)
                    out.append(f"{op.addr + i:02X}={(wire(v) if op.wide else v):0{digits}X}")
        return out
    return lines(prog.ops[:prog.loop_start]) + lines(prog.ops[prog.loop_start:]) * loops


@cocotb.test()
async def test_generated_driver(dut):
    spec, ir_path, prog = load()
    Clock(dut.clk, CLK_PERIOD_NS, unit="ns").start()
    if spec.bus == "i2c":
        model = IRChipModel(dut.scl, dut.sda, dut.s_scl_oe, dut.s_sda_oe, address=int(spec.i2c_address, 16),
                            ir_path=ir_path, data=sample_data(spec.chip))
    else:
        sb = spi_bus(RegMap.load(ir_path), mode=spec.spi_mode, spi_hz=spec.spi_hz)
        model = IRSPIChipModel(dut.sclk, dut.mosi, dut.miso, dut.cs_n, ir_path=ir_path,
                               cpol=sb.cpol, cpha=sb.cpha, data=sample_data(spec.chip))
    rx = UartRx(dut.uart_tx, BAUD)
    dut.rst.value = 1
    await ClockCycles(dut.clk, 10)
    dut.rst.value = 0
    model.start()
    rx.start()

    # Run until two full passes of the loop have printed.
    want = expected_lines(prog, model, loops=2)
    waited = 0.0
    while len(rx.lines) < len(want):
        await Timer(100, unit="us")
        waited += 0.1
        assert waited < 60, f"timed out after {len(rx.lines)}/{len(want)} lines: {rx.lines[-5:]}"

    assert rx.framing_errors == 0
    assert rx.lines[:len(want)] == want
    assert model.violations == [], model.violations
    if spec.bus == "spi":
        assert model.errors == [], model.errors[:5]  # mode, SCLK rate, frame length
    assert int(dut.err_seen.value) == 0

    # Every configured write landed in the model with the intended value.
    for op in prog.ops:
        if op.kind == "WR" and model.access.get(op.addr) == "rw":
            value = ((op.arg & 0xFF) << 8 | op.arg >> 8) if op.wide and model.lsb_first else op.arg
            assert model.regs[op.addr] == value, f"0x{op.addr:02X} = 0x{model.regs[op.addr]:02X}"
    dut._log.info(f"{spec.chip}: {len(want)} UART lines matched, {len(model.writes)} writes, no violations")

    if spec.chip.upper() == "ADXL345":
        sys.path.insert(0, str(ROOT / "host"))
        from adxl345_decode import Decoder as AccelDecoder
        dec = AccelDecoder()
        samples = [s for s in (dec.feed(l) for l in rx.lines) if s]
        assert dec.devid == 0xE5 and len(samples) >= 2
        assert samples[0].z_g == 1.0
        dut._log.info(f"decoded x={samples[0].x_g:+.3f} g, y={samples[0].y_g:+.3f} g, "
                      f"z={samples[0].z_g:+.3f} g from the generated SPI driver")

    if spec.chip.upper() == "TMP117":
        sys.path.insert(0, str(ROOT / "host"))
        from tmp117_decode import Decoder as TempDecoder
        dec = TempDecoder()
        temps = [t for t in (dec.feed(l) for l in rx.lines) if t is not None]
        assert dec.device_id == 0x0117 and len(temps) >= 2
        assert temps[0] == 25.0
        dut._log.info(f"decoded {temps[0]:.4f} C from 16-bit reads by the generated driver")

    if spec.chip.upper() == "BME280":
        sys.path.insert(0, str(ROOT / "host"))
        from bme280_decode import Decoder
        dec = Decoder()
        readings = [r for r in (dec.feed(l) for l in rx.lines) if r]
        assert dec.chip_id == 0x60 and readings
        assert readings[0].temperature_c == 25.08
        dut._log.info(f"decoded {readings[0].temperature_c:.2f} C, {readings[0].pressure_pa / 100:.2f} hPa, "
                      f"{readings[0].humidity_pct:.1f} %RH from the generated driver")
