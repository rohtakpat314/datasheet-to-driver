"""Generic cocotb I2C target (slave) model.

Watches the open-drain bus (scl, sda) and drives it through scl_oe / sda_oe,
where 1 pulls the line low. Supports register-pointer style devices:

    write: START, ADDR+W, REG, DATA..., STOP
    read:  START, ADDR+W, REG, rSTART, ADDR+R, DATA... (master NACKs last), STOP

Subclasses provide read_reg() and write_reg(). Models whose registers are
wider than a byte override the byte-stream hooks (set_pointer, begin_read,
next_read_byte, write_byte) instead.
"""

from __future__ import annotations

import cocotb
from cocotb.handle import SimHandleBase
from cocotb.triggers import Edge, FallingEdge, First, RisingEdge, Timer


class BusCondition(Exception):
    """A START or STOP condition seen in the middle of a byte."""

    def __init__(self, kind: str) -> None:
        super().__init__(kind)
        self.kind = kind  # "start" or "stop"


class I2CTarget:
    def __init__(
        self,
        scl: SimHandleBase,
        sda: SimHandleBase,
        scl_oe: SimHandleBase,
        sda_oe: SimHandleBase,
        address: int,
        stretch_ns: int = 0,
    ) -> None:
        self.scl, self.sda = scl, sda
        self.scl_oe, self.sda_oe = scl_oe, sda_oe
        self.address = address
        self.stretch_ns = stretch_ns
        self.pointer = 0
        self.log: list[str] = []  # human-readable transaction log
        self.scl_oe.value = 0
        self.sda_oe.value = 0

    # Register interface, overridden by device models.
    def read_reg(self, reg: int) -> int:
        return 0xFF

    def write_reg(self, reg: int, value: int) -> None:
        pass

    # Byte-stream hooks: one byte per register, pointer auto-increments.
    def set_pointer(self, pointer: int) -> None:
        self.pointer = pointer

    def begin_read(self) -> None:
        pass

    def next_read_byte(self) -> int:
        value = self.read_reg(self.pointer) & 0xFF
        self.log.append(f"read  0x{self.pointer:02x} -> 0x{value:02x}")
        self.pointer = (self.pointer + 1) & 0xFF
        return value

    def write_byte(self, value: int) -> None:
        self.log.append(f"write 0x{self.pointer:02x} <- 0x{value:02x}")
        self.write_reg(self.pointer, value)
        self.pointer = (self.pointer + 1) & 0xFF

    def start(self) -> None:
        cocotb.start_soon(self._run())

    # Bus primitives -------------------------------------------------------

    async def _wait_start(self) -> None:
        """Wait for SDA falling while SCL is high."""
        while True:
            await FallingEdge(self.sda)
            if int(self.scl.value) == 1:
                return

    async def _recv_bit(self) -> int:
        """Sample one bit on SCL high. Raises BusCondition on START/STOP."""
        await RisingEdge(self.scl)
        bit = int(self.sda.value)
        scl_fall = FallingEdge(self.scl)
        sda_edge = Edge(self.sda)
        fired = await First(scl_fall, sda_edge)
        if fired is sda_edge:
            raise BusCondition("start" if int(self.sda.value) == 0 else "stop")
        return bit

    async def _recv_byte(self) -> int:
        value = 0
        for _ in range(8):
            value = (value << 1) | await self._recv_bit()
        return value

    async def _send_ack(self, ack: bool) -> None:
        """Drive the ACK bit. Called with SCL low."""
        self.sda_oe.value = 1 if ack else 0
        if self.stretch_ns:
            self.scl_oe.value = 1
            await Timer(self.stretch_ns, unit="ns")
            self.scl_oe.value = 0
        await RisingEdge(self.scl)
        await FallingEdge(self.scl)
        self.sda_oe.value = 0

    async def _send_byte(self, value: int) -> bool:
        """Send a byte, MSB first. Returns True if the master ACKed."""
        for i in range(7, -1, -1):
            self.sda_oe.value = 0 if (value >> i) & 1 else 1
            await RisingEdge(self.scl)
            await FallingEdge(self.scl)
        self.sda_oe.value = 0
        await RisingEdge(self.scl)
        acked = int(self.sda.value) == 0
        await FallingEdge(self.scl)
        return acked

    # Transaction handling -------------------------------------------------

    async def _run(self) -> None:
        await self._wait_start()
        while True:
            try:
                await self._transaction()
                await self._wait_start()  # after STOP or a NACKed read
            except BusCondition as cond:
                self.sda_oe.value = 0
                if cond.kind == "stop":
                    await self._wait_start()
                # "start": repeated START, go straight into the next transaction

    async def _transaction(self) -> None:
        await FallingEdge(self.scl)  # master pulls SCL low after START
        header = await self._recv_byte()
        addr, rnw = header >> 1, header & 1
        if addr != self.address:
            self.log.append(f"addr 0x{addr:02x} ignored")
            return  # no ACK; wait for the next START
        await self._send_ack(True)

        if rnw:
            self.begin_read()
            while True:
                if not await self._send_byte(self.next_read_byte() & 0xFF):
                    return  # master NACK: STOP follows
        else:
            self.set_pointer(await self._recv_byte())
            await self._send_ack(True)
            while True:
                value = await self._recv_byte()  # START/STOP raise out of here
                self.write_byte(value)
                await self._send_ack(True)
