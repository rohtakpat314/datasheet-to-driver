"""cocotb tests: spi_reg_master against the ADXL345 model.

The SPI mode comes from SPI_CPOL / SPI_CPHA, set by test_runner.py to match the
parameters the testbench was built with. The real ADXL345 uses mode 3; the
other modes check that the master is correct for any device.
"""

from __future__ import annotations

import json
import os
from pathlib import Path

import cocotb
from cocotb.clock import Clock
from cocotb.triggers import ClockCycles

import adxl345_model as adxl
from adxl345_model import ADXL345Model
from ir_chip_model import IRSPIChipModel
from reg_port import read, write

ROOT = Path(__file__).resolve().parent.parent

CLK_PERIOD_NS = 100  # 10 MHz, matches tb_spi
CPOL = int(os.environ.get("SPI_CPOL", "1"))
CPHA = int(os.environ.get("SPI_CPHA", "1"))


async def setup(dut) -> ADXL345Model:
    Clock(dut.clk, CLK_PERIOD_NS, unit="ns").start()
    dut.req.value = 0
    dut.we.value = 0
    dut.wide.value = 0
    dut.addr.value = 0
    dut.wdata.value = 0
    model = ADXL345Model(
        dut.sclk, dut.mosi, dut.miso, dut.cs_n,
        cpol=CPOL, cpha=CPHA, bits_per_frame=16,
    )
    dut.rst.value = 1
    await ClockCycles(dut.clk, 5)
    dut.rst.value = 0
    await ClockCycles(dut.clk, 5)
    assert int(dut.cs_n.value) == 1, "CS must idle high"
    assert int(dut.sclk.value) == CPOL, f"SCLK must idle at CPOL={CPOL}"
    model.start()
    return model


def check_bus(model: ADXL345Model, frames: int) -> None:
    assert not model.errors, "bus violations:\n" + "\n".join(model.errors)
    assert model.frames == frames, f"{model.frames} CS frames, expected {frames}"


@cocotb.test()
async def test_read_devid(dut):
    """Reading 0x00 returns the ADXL345 device ID 0xE5."""
    model = await setup(dut)
    value, err = await read(dut, adxl.DEVID)
    assert not err
    assert value == adxl.DEVID_VALUE, f"DEVID 0x{value:02x}, expected 0xE5"
    check_bus(model, 1)


@cocotb.test()
async def test_reset_values(dut):
    """Control registers read back their datasheet reset values."""
    model = await setup(dut)
    for reg, expected in adxl.RESET_VALUES.items():
        value, _ = await read(dut, reg)
        assert value == expected, f"reg 0x{reg:02x} = 0x{value:02x}, expected 0x{expected:02x}"
    check_bus(model, len(adxl.RESET_VALUES))


@cocotb.test()
async def test_write_read_back(dut):
    """Writable registers hold what was written, including all-ones and alternating bits."""
    model = await setup(dut)
    cases = [(adxl.POWER_CTL, 0x08), (adxl.DATA_FORMAT, 0x0B), (adxl.BW_RATE, 0x0F),
             (adxl.OFSX, 0xFF), (adxl.OFSY, 0xA5), (adxl.OFSZ, 0x5A)]
    for reg, value in cases:
        assert not await write(dut, reg, value)
        assert model.regs[reg] == value, f"model got 0x{model.regs[reg]:02x} for 0x{reg:02x}"
        got, _ = await read(dut, reg)
        assert got == value, f"reg 0x{reg:02x}: wrote 0x{value:02x}, read 0x{got:02x}"
    check_bus(model, 2 * len(cases))


@cocotb.test()
async def test_devid_read_only(dut):
    """Writes to the read-only DEVID are ignored."""
    model = await setup(dut)
    await write(dut, adxl.DEVID, 0x12)
    value, _ = await read(dut, adxl.DEVID)
    assert value == adxl.DEVID_VALUE
    check_bus(model, 2)


@cocotb.test()
async def test_data_block(dut):
    """Each DATAX0..DATAZ1 register reads its expected byte."""
    model = await setup(dut)
    for i, expected in enumerate(adxl.RAW_DATA):
        value, _ = await read(dut, adxl.DATAX0 + i)
        assert value == expected
    check_bus(model, len(adxl.RAW_DATA))


@cocotb.test()
async def test_command_byte(dut):
    """Read sets bit 7, write clears it, and MB (bit 6) is never set."""
    model = await setup(dut)
    seen: list[int] = []
    original = model.on_byte

    def spy(value: int, index: int) -> int:
        if index == 0:
            seen.append(value)
        return original(value, index)

    model.on_byte = spy
    await read(dut, adxl.POWER_CTL)
    await write(dut, adxl.POWER_CTL, 0x08)
    await read(dut, 0xFF)  # address wider than 6 bits is masked
    assert seen == [0x80 | adxl.POWER_CTL, adxl.POWER_CTL, 0x80 | 0x3F], [hex(v) for v in seen]
    check_bus(model, 3)


@cocotb.test()
async def test_err_never_set(dut):
    """SPI has no acknowledge, so err stays low."""
    model = await setup(dut)
    _, err = await read(dut, adxl.DEVID)
    assert not err
    assert not await write(dut, adxl.POWER_CTL, 0x08)
    check_bus(model, 2)


@cocotb.test()
async def test_back_to_back(dut):
    """Sixteen accesses in a row; CS framing and timing stay within limits."""
    model = await setup(dut)
    for i in range(8):
        assert not await write(dut, adxl.OFSX, i * 0x11)
        value, _ = await read(dut, adxl.OFSX)
        assert value == i * 0x11
    check_bus(model, 16)


# --- 16-bit registers ------------------------------------------------------------
# TMP117's 16-bit register file, given an SPI interface with the testbench's
# command-byte layout, so 24-clock frames are checked in all four modes.

def wide_spi_ir() -> Path:
    ir = json.loads((ROOT / "ir" / "tmp117.json").read_text(encoding="utf-8"))
    ir["bus"].update(protocols=["spi"], spi_modes=[0, 1, 2, 3], spi_max_hz=10_000_000, spi_read_bit=7,
                     spi_read_is_one=True, spi_multibyte_bit=None, spi_address_bits=6)
    path = ROOT / "build" / f"wide_spi_ir_mode{CPOL << 1 | CPHA}.json"
    path.parent.mkdir(exist_ok=True)
    path.write_text(json.dumps(ir), encoding="utf-8")
    return path


async def setup_wide(dut) -> IRSPIChipModel:
    Clock(dut.clk, CLK_PERIOD_NS, unit="ns").start()
    dut.req.value = dut.we.value = dut.wide.value = dut.addr.value = dut.wdata.value = 0
    model = IRSPIChipModel(dut.sclk, dut.mosi, dut.miso, dut.cs_n, ir_path=wide_spi_ir(),
                           cpol=CPOL, cpha=CPHA, data={0x00: 0x0C80})
    dut.rst.value = 1
    await ClockCycles(dut.clk, 5)
    dut.rst.value = 0
    await ClockCycles(dut.clk, 5)
    model.start()
    return model


@cocotb.test()
async def test_16bit_read(dut):
    """A wide read is one 24-clock frame returning both bytes, MSB first."""
    model = await setup_wide(dut)
    assert (await read(dut, 0x0F, wide=True))[0] == 0x0117
    assert (await read(dut, 0x00, wide=True))[0] == 0x0C80
    assert not model.errors, model.errors
    assert model.frames == 2


@cocotb.test()
async def test_16bit_write_read_back(dut):
    """A wide write lands as one 16-bit value; 8-bit accesses still work after it."""
    model = await setup_wide(dut)
    for value in (0xBEEF, 0x0001, 0x8000):
        assert not await write(dut, 0x02, value, wide=True)
        assert model.regs[0x02] == value, f"model holds 0x{model.regs[0x02]:04X}"
        assert (await read(dut, 0x02, wide=True))[0] == value
    assert (await read(dut, 0x0F))[0] == 0x01        # 8-bit read: first byte only, high half 0
    assert not model.errors and model.violations == []
