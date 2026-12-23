"""Drives the shared register-access port (req/we/wide/addr/wdata -> rdata/ack/err)."""

from __future__ import annotations

from cocotb.triggers import RisingEdge

TIMEOUT_CYCLES = 30_000


async def access(dut, we: bool, addr: int, wdata: int = 0, wide: bool = False) -> tuple[int, bool]:
    """Run one register access (16-bit if wide); return (rdata, err)."""
    await RisingEdge(dut.clk)
    dut.req.value = 1
    dut.we.value = int(we)
    dut.wide.value = int(wide)
    dut.addr.value = addr
    dut.wdata.value = wdata
    await RisingEdge(dut.clk)
    dut.req.value = 0
    for _ in range(TIMEOUT_CYCLES):
        await RisingEdge(dut.clk)
        if int(dut.ack.value):
            return int(dut.rdata.value), bool(int(dut.err.value))
    raise TimeoutError(f"no ack for {'write' if we else 'read'} of 0x{addr:02x}")


async def read(dut, addr: int, wide: bool = False) -> tuple[int, bool]:
    return await access(dut, False, addr, wide=wide)


async def write(dut, addr: int, value: int, wide: bool = False) -> bool:
    """Returns err."""
    _, err = await access(dut, True, addr, value, wide=wide)
    return err
