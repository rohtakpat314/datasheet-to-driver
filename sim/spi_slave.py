"""Generic cocotb SPI target (slave) model, any mode.

Samples MOSI and drives MISO on the edges the mode defines:
    CPHA 0: sample on the leading edge, drive on the trailing edge
            (first bit is on MISO as soon as CS falls)
    CPHA 1: drive on the leading edge, sample on the trailing edge
A leading edge is one that leaves the idle level CPOL.

Subclasses implement begin() and on_byte(): on_byte() gets each received byte
and returns the byte to shift out next. The model also checks the bus against
the device's datasheet limits and records any violation in self.errors.
"""

from __future__ import annotations

import cocotb
from cocotb.handle import SimHandleBase
from cocotb.simtime import get_sim_time
from cocotb.triggers import Edge, FallingEdge, First, RisingEdge
from cocotb.types import Logic


class SPITarget:
    def __init__(
        self,
        sclk: SimHandleBase,
        mosi: SimHandleBase,
        miso: SimHandleBase,
        cs_n: SimHandleBase,
        cpol: int,
        cpha: int,
        max_sclk_hz: float,
        bits_per_frame: int | None = None,
    ) -> None:
        self.sclk, self.mosi, self.miso, self.cs_n = sclk, mosi, miso, cs_n
        self.cpol, self.cpha = cpol, cpha
        self.min_half_period_ns = 1e9 / (2 * max_sclk_hz)
        self.bits_per_frame = bits_per_frame
        self.errors: list[str] = []
        self.log: list[str] = []
        self.frames = 0
        self.miso.value = Logic("Z")

    def begin(self) -> None:
        """Called at each CS falling edge."""

    def on_byte(self, value: int, index: int) -> int:
        """Called with each received byte; returns the next byte to send."""
        return 0x00

    def start(self) -> None:
        cocotb.start_soon(self._run())

    def _error(self, msg: str) -> None:
        self.errors.append(f"{get_sim_time('ns'):.0f} ns: {msg}")

    async def _run(self) -> None:
        while True:
            await FallingEdge(self.cs_n)
            await self._frame()

    async def _frame(self) -> None:
        if int(self.sclk.value) != self.cpol:
            self._error(f"SCLK not at idle level {self.cpol} when CS fell")
        self.begin()

        out_shift = 0x00
        in_byte = 0
        bits = 0
        last_edge = get_sim_time("ns")

        # CPHA 0: the first bit must be valid before the first edge.
        self.miso.value = 0
        if self.cpha == 0:
            self.miso.value = (out_shift >> 7) & 1
            out_shift = (out_shift << 1) & 0xFF

        sclk_edge = Edge(self.sclk)
        cs_rise = RisingEdge(self.cs_n)
        while True:
            fired = await First(sclk_edge, cs_rise)
            if fired is cs_rise:
                break

            now = get_sim_time("ns")
            if now - last_edge < self.min_half_period_ns - 1e-6:
                self._error(
                    f"SCLK half period {now - last_edge:.0f} ns is shorter than "
                    f"{self.min_half_period_ns:.0f} ns"
                )
            last_edge = now

            leading = int(self.sclk.value) != self.cpol
            sample = leading if self.cpha == 0 else not leading
            if sample:
                in_byte = ((in_byte << 1) | int(self.mosi.value)) & 0xFF
                bits += 1
                if bits % 8 == 0:
                    out_shift = self.on_byte(in_byte, bits // 8 - 1) & 0xFF
                    in_byte = 0
            else:
                self.miso.value = (out_shift >> 7) & 1
                out_shift = (out_shift << 1) & 0xFF

        self.miso.value = Logic("Z")
        self.frames += 1
        if bits % 8:
            self._error(f"CS rose after {bits} bits, not a whole number of bytes")
        if self.bits_per_frame is not None and bits != self.bits_per_frame:
            self._error(f"frame had {bits} bits, expected {self.bits_per_frame}")
