"""Decode ADXL345 UART lines (from the generated SPI driver) into g.

The driver prints DATAX0..DATAZ1 (0x32..0x37) as "32=04" ... each sample.
Full-resolution mode keeps 3.9 mg/LSB at every range (datasheet: 4 mg/LSB
typical scale factor, 256 LSB/g), right-justified, two's complement.
"""

from __future__ import annotations

from dataclasses import dataclass

DATAX0 = 0x32
LSB_PER_G = 256
DEVID = 0xE5


@dataclass
class Sample:
    x_g: float
    y_g: float
    z_g: float


def to_g(lo: int, hi: int) -> float:
    raw = (hi << 8) | lo
    if raw & 0x8000:
        raw -= 1 << 16
    return raw / LSB_PER_G


class Decoder:
    def __init__(self) -> None:
        self.devid: int | None = None
        self.regs: dict[int, int] = {}

    def feed(self, line: str) -> Sample | None:
        """Feed one line; returns a Sample when DATAZ1 completes a reading."""
        if "=" not in line:
            return None
        a, v = line.strip().split("=")
        addr, value = int(a, 16), int(v, 16)
        if addr == 0x00:
            self.devid = value
        self.regs[addr] = value
        if addr != DATAX0 + 5 or not all(DATAX0 + i in self.regs for i in range(6)):
            return None
        r = [self.regs.pop(DATAX0 + i) for i in range(6)]
        return Sample(to_g(r[0], r[1]), to_g(r[2], r[3]), to_g(r[4], r[5]))
