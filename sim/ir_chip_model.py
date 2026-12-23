"""Chip models built from an extracted IR: no hand-written model needed.

Registers start at their reset values. Writes follow the IR's access types:
read-only registers ignore writes, write-only registers read back 0, and only
the bits of writable fields change. Writes the datasheet doesn't allow (to a
read-only, reserved or unlisted register) are recorded in `violations`, so a
generated driver that pokes the wrong register fails its test.

`data` overrides read values, e.g. calibration bytes or a measurement, so the
same model can feed a decoder with realistic numbers.

16-bit registers (width 16 in the IR) move as two bytes, high byte first;
the register pointer advances once per register, not once per byte.

IRChipModel is the I2C version; IRSPIChipModel decodes the SPI command byte
using the layout the IR gives (read bit and polarity, multi-byte bit,
address bits) and checks SCLK against the datasheet maximum.
"""

from __future__ import annotations

import json
from pathlib import Path

from i2c_slave import I2CTarget
from spi_slave import SPITarget


def _hex(v: str) -> int:
    return int(v, 16)


class IRRegisters:
    """Register-file behaviour shared by the bus-specific models."""

    def _load_ir(self, ir_path: Path, data: dict[int, int] | None) -> dict:
        ir = json.loads(Path(ir_path).read_text(encoding="utf-8"))
        self.chip = ir["chip"]
        self.access: dict[int, str] = {}
        self.write_mask: dict[int, int] = {}
        self.reset: dict[int, int] = {}
        self.names: dict[int, str] = {}
        self.width: dict[int, int] = {}
        for reg in ir["registers"]:
            a = _hex(reg["address"])
            self.names[a] = reg["name"]
            self.width[a] = reg["width"]
            self.access[a] = reg["access"]
            self.reset[a] = _hex(reg["reset"]) if reg.get("reset") else 0
            mask = 0
            for f in reg.get("fields", []):
                if f["access"] != "ro":
                    mask |= ((1 << (f["msb"] - f["lsb"] + 1)) - 1) << f["lsb"]
            if not reg.get("fields") and reg["access"] != "ro":
                mask = (1 << reg["width"]) - 1
            self.write_mask[a] = mask
        self.data = dict(data or {})
        self.violations: list[str] = []
        self.writes: list[tuple[int, int]] = []
        self.regs: dict[int, int] = dict(self.reset)
        self._phase = 0      # byte index inside a 16-bit register
        self._wbuf = 0
        self.lsb_first = ir["bus"].get("byte_order") == "lsb_first"
        return ir

    # Byte streams: 8-bit registers are one byte, 16-bit registers two (MSB first).
    def _restart(self) -> None:
        self._phase = 0

    def stream_read(self, advance: bool) -> int:
        if self.width.get(self.pointer, 8) == 16:
            word = self.read_reg(self.pointer)
            high_first = (self._phase == 0) != self.lsb_first
            byte = (word >> 8) if high_first else word
            self._phase ^= 1
            if self._phase == 0 and advance:
                self.pointer = (self.pointer + 1) & 0xFF
            return byte & 0xFF
        byte = self.read_reg(self.pointer) & 0xFF
        if advance:
            self.pointer = (self.pointer + 1) & 0xFF
        return byte

    def stream_write(self, value: int, advance: bool) -> None:
        if self.width.get(self.pointer, 8) == 16:
            if self._phase == 0:
                self._wbuf, self._phase = value, 1
                return
            first, self._phase = self._wbuf, 0
            value = (value << 8 | first) if self.lsb_first else (first << 8 | value)
        self.write_reg(self.pointer, value)
        if advance:
            self.pointer = (self.pointer + 1) & 0xFF

    def read_reg(self, reg: int) -> int:
        if self.access.get(reg) == "wo":
            return 0x00
        if reg in self.data:
            return self.data[reg]
        return self.regs.get(reg, 0x00)

    def write_reg(self, reg: int, value: int) -> None:
        self.writes.append((reg, value))
        acc = self.access.get(reg)
        if acc is None:
            self.violations.append(f"write 0x{value:02X} to unlisted register 0x{reg:02X}")
            return
        if acc == "ro":
            self.violations.append(f"write 0x{value:02X} to read-only {self.names[reg]} (0x{reg:02X})")
            return
        mask = self.write_mask[reg]
        if value & ~mask & ((1 << self.width.get(reg, 8)) - 1):
            self.violations.append(
                f"write 0x{value:02X} to {self.names[reg]} sets bits outside writable fields (mask 0x{mask:02X})")
        self.regs[reg] = (self.regs.get(reg, 0) & ~mask) | (value & mask)


class IRChipModel(IRRegisters, I2CTarget):
    def __init__(self, *args, ir_path: Path, data: dict[int, int] | None = None, **kwargs) -> None:
        I2CTarget.__init__(self, *args, **kwargs)
        self._load_ir(ir_path, data)

    def set_pointer(self, pointer: int) -> None:
        self.pointer = pointer
        self._restart()

    def begin_read(self) -> None:
        self._restart()

    def next_read_byte(self) -> int:
        return self.stream_read(advance=True)

    def write_byte(self, value: int) -> None:
        self.stream_write(value, advance=True)


class IRSPIChipModel(IRRegisters, SPITarget):
    def __init__(self, sclk, mosi, miso, cs_n, *, ir_path: Path, cpol: int, cpha: int,
                 data: dict[int, int] | None = None) -> None:
        ir = json.loads(Path(ir_path).read_text(encoding="utf-8"))
        bus = ir["bus"]
        max_hz = bus.get("spi_max_hz") or 10_000_000
        SPITarget.__init__(self, sclk, mosi, miso, cs_n, cpol, cpha, max_hz)
        self._load_ir(ir_path, data)
        if bus.get("spi_modes") and (cpol << 1 | cpha) not in bus["spi_modes"]:
            self._error(f"SPI mode {cpol << 1 | cpha} is not one the datasheet allows: {bus['spi_modes']}")
        rb = bus.get("spi_read_bit", 7)
        self.read_mask = 1 << rb
        self.read_is_one = bus.get("spi_read_is_one", True)
        mb = bus.get("spi_multibyte_bit")
        self.mb_mask = (1 << mb) if mb is not None else 0
        self.addr_mask = (1 << (bus.get("spi_address_bits") or 6)) - 1
        self.reading = False
        self.multibyte = False
        self.pointer = 0

    def begin(self) -> None:
        self.reading = False

    def on_byte(self, value: int, index: int) -> int:
        if index == 0:
            self.reading = bool(value & self.read_mask) == self.read_is_one
            self.multibyte = bool(value & self.mb_mask)
            self.pointer = value & self.addr_mask
            self._restart()
            return self.stream_read(self.multibyte) if self.reading else 0x00
        if self.reading:
            return self.stream_read(self.multibyte)
        self.stream_write(value, self.multibyte)
        return 0x00
