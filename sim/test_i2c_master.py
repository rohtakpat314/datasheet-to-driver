"""cocotb tests: i2c_reg_master against the BME280 model (8-bit) and a TMP117
model built from its extracted IR (16-bit registers)."""

from __future__ import annotations

from pathlib import Path

import cocotb
from cocotb.clock import Clock
from cocotb.triggers import ClockCycles

import bme280_model as bme
from bme280_model import BME280Model
from ir_chip_model import IRChipModel
from reg_port import read, write

TMP117_IR = Path(__file__).resolve().parent.parent / "ir" / "tmp117.json"

CLK_PERIOD_NS = 250  # 4 MHz, matches tb_i2c


async def setup(dut, model_address: int = 0x76, stretch_ns: int = 0) -> BME280Model:
    Clock(dut.clk, CLK_PERIOD_NS, unit="ns").start()
    dut.req.value = 0
    dut.we.value = 0
    dut.wide.value = 0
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


# --- 16-bit registers (TMP117) --------------------------------------------------

async def setup_tmp117(dut, model_address: int = 0x76) -> IRChipModel:
    """TMP117 register file at the testbench's device address."""
    Clock(dut.clk, CLK_PERIOD_NS, unit="ns").start()
    dut.req.value = dut.we.value = dut.wide.value = dut.addr.value = dut.wdata.value = 0
    model = IRChipModel(dut.scl, dut.sda, dut.s_scl_oe, dut.s_sda_oe, address=model_address,
                        ir_path=TMP117_IR, data={0x00: 0x0C80})
    dut.rst.value = 1
    await ClockCycles(dut.clk, 5)
    dut.rst.value = 0
    await ClockCycles(dut.clk, 5)
    model.start()
    return model


@cocotb.test()
async def test_16bit_read(dut):
    """A wide read returns both bytes, MSB first: Device_ID 0x0117, Temp_Result 0x0C80."""
    model = await setup_tmp117(dut)
    assert await read(dut, 0x0F, wide=True) == (0x0117, False)
    assert await read(dut, 0x00, wide=True) == (0x0C80, False)
    assert model.violations == []


@cocotb.test()
async def test_16bit_write_read_back(dut):
    """A wide write lands as one 16-bit value and reads back unchanged."""
    model = await setup_tmp117(dut)
    for value in (0x1234, 0xFFFF, 0x8001):
        assert not await write(dut, 0x02, value, wide=True)      # THigh_Limit
        assert model.regs[0x02] == value, f"model holds 0x{model.regs[0x02]:04X}"
        assert await read(dut, 0x02, wide=True) == (value, False)
    assert model.violations == []


@cocotb.test()
async def test_narrow_read_clears_high_byte(dut):
    """After a wide read, an 8-bit read returns only its byte; rdata[15:8] is 0."""
    await setup_tmp117(dut)
    await read(dut, 0x0F, wide=True)
    assert await read(dut, 0x0F) == (0x01, False)                # first byte of 0x0117


@cocotb.test()
async def test_16bit_nack(dut):
    """Wide accesses to an absent device fail cleanly with err."""
    model = await setup_tmp117(dut, model_address=0x77)
    _, err = await read(dut, 0x0F, wide=True)
    assert err
    assert await write(dut, 0x02, 0x1234, wide=True)
    assert model.writes == []
