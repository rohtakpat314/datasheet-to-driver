"""cocotb UART receiver (8N1) that collects text lines."""

from __future__ import annotations

import cocotb
from cocotb.handle import SimHandleBase
from cocotb.triggers import FallingEdge, Timer


class UartRx:
    def __init__(self, tx: SimHandleBase, baud: int) -> None:
        self.tx = tx
        self.bit_ns = 1e9 / baud
        self.lines: list[str] = []
        self.framing_errors = 0
        self._partial = ""

    def start(self) -> None:
        cocotb.start_soon(self._run())

    async def _run(self) -> None:
        while True:
            await FallingEdge(self.tx)
            await Timer(self.bit_ns * 1.5, unit="ns")  # middle of bit 0
            value = 0
            for i in range(8):
                value |= int(self.tx.value) << i
                await Timer(self.bit_ns, unit="ns")
            if int(self.tx.value) != 1:
                self.framing_errors += 1
            ch = chr(value)
            if ch == "\n":
                self.lines.append(self._partial)
                self._partial = ""
            else:
                self._partial += ch
