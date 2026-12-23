"""cocotb tests: i2c_reg_master against the BME280 model."""

from __future__ import annotations

import cocotb
from cocotb.clock import Clock
from cocotb.triggers import ClockCycles

import bme280_model as bme
from bme280_model import BME280Model
from reg_port import read, write

CLK_PERIOD_NS = 250  # 4 MHz, matches tb_i2c


async def setup(dut, model_address: int = 0x76, stretch_ns: int = 0) -> BME280Model:
    Clock(dut.clk, CLK_PERIOD_NS, unit="ns").start()
    dut.req.value = 0
    dut.we.value = 0
    dut.addr.value = 0
    dut.wdata.value = 0
    model = BME280Model(
        dut.scl, dut.sda, dut.s_scl_oe, dut.s_sda_oe,
        address=model_address, stretch_ns=stretch_ns,
    )
    dut.rst.value = 1
    await ClockCycles(dut.clk, 5)
    dut.rst.value = 0
    await ClockCycles(dut.clk, 5)
    model.start()
    return model


@cocotb.test()
async def test_read_chip_id(dut):
    """Reading 0xD0 returns the BME280 chip ID 0x60."""
    await setup(dut)
    value, err = await read(dut, bme.CHIP_ID)
    assert not err, "unexpected NACK"
    assert value == bme.CHIP_ID_VALUE, f"chip_id 0x{value:02x}, expected 0x60"


@cocotb.test()
async def test_reset_values(dut):
    """Control registers read back their reset value 0x00."""
    await setup(dut)
    for reg in (bme.CTRL_HUM, bme.CTRL_MEAS, bme.CONFIG):
        value, err = await read(dut, reg)
        assert not err
        assert value == 0x00, f"reg 0x{reg:02x} = 0x{value:02x} after reset"


@cocotb.test()
async def test_write_read_back(dut):
    """Writable registers hold what was written."""
    model = await setup(dut)
    for reg, value in ((bme.CTRL_HUM, 0x01), (bme.CTRL_MEAS, 0x27), (bme.CONFIG, 0xA0)):
        assert not await write(dut, reg, value)
        assert model.regs[reg] == value, "model did not receive the write"
        got, err = await read(dut, reg)
        assert not err
        assert got == value, f"reg 0x{reg:02x}: wrote 0x{value:02x}, read 0x{got:02x}"


@cocotb.test()
async def test_chip_id_read_only(dut):
    """Writes to the read-only chip ID are ignored."""
    await setup(dut)
    assert not await write(dut, bme.CHIP_ID, 0x12)
    value, _ = await read(dut, bme.CHIP_ID)
    assert value == bme.CHIP_ID_VALUE


@cocotb.test()
async def test_soft_reset(dut):
    """Writing 0xB6 to 0xE0 restores reset values."""
    await setup(dut)
    assert not await write(dut, bme.CTRL_MEAS, 0x27)
    assert not await write(dut, bme.RESET, bme.RESET_WORD)
    value, _ = await read(dut, bme.CTRL_MEAS)
    assert value == 0x00, f"ctrl_meas 0x{value:02x} after soft reset"


@cocotb.test()
async def test_raw_data_block(dut):
    """Each raw measurement register reads its expected byte."""
    await setup(dut)
    for i, expected in enumerate(bme.RAW_DATA):
        value, err = await read(dut, 0xF7 + i)
        assert not err
        assert value == expected


@cocotb.test()
async def test_wrong_address_nack(dut):
    """With the chip at 0x77, an access to 0x76 is NACKed and flags err."""
    model = await setup(dut, model_address=0x77)
    _, err = await read(dut, bme.CHIP_ID)
    assert err, "expected NACK from absent device"
    assert await write(dut, bme.CTRL_MEAS, 0x27), "write should also be NACKed"
    assert model.regs[bme.CTRL_MEAS] == 0x00


@cocotb.test()
async def test_clock_stretching(dut):
    """The master waits while the target holds SCL low."""
    await setup(dut, stretch_ns=20_000)
    value, err = await read(dut, bme.CHIP_ID)
    assert not err
    assert value == bme.CHIP_ID_VALUE


@cocotb.test()
async def test_back_to_back(dut):
    """Sixteen accesses in a row with no idle gap all succeed."""
    await setup(dut)
    for i in range(8):
        assert not await write(dut, bme.CTRL_MEAS, i * 0x11)
        value, err = await read(dut, bme.CTRL_MEAS)
        assert not err and value == i * 0x11
