"""cocotb tests: spi_reg_master against the ADXL345 model.

The SPI mode comes from SPI_CPOL / SPI_CPHA, set by test_runner.py to match the
parameters the testbench was built with. The real ADXL345 uses mode 3; the
other modes check that the master is correct for any device.
"""

from __future__ import annotations

import os

import cocotb
from cocotb.clock import Clock
from cocotb.triggers import ClockCycles

import adxl345_model as adxl
from adxl345_model import ADXL345Model
from reg_port import read, write

CLK_PERIOD_NS = 100  # 10 MHz, matches tb_spi
CPOL = int(os.environ.get("SPI_CPOL", "1"))
CPHA = int(os.environ.get("SPI_CPHA", "1"))


async def setup(dut) -> ADXL345Model:
    Clock(dut.clk, CLK_PERIOD_NS, unit="ns").start()
    dut.req.value = 0
    dut.we.value = 0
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
