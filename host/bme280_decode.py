"""Decode the FPGA's UART register dump into BME280 readings.

Line format from reg_sequencer:  AA=VV (read)  AA<VV (write)  AA! (NACK)

Compensation follows the BME280 datasheet (Bosch): integer temperature, and the
double-precision pressure and humidity formulas.
"""

from __future__ import annotations

import re
from dataclasses import dataclass

LINE = re.compile(r"^([0-9A-F]{2})([=<!])([0-9A-F]{2})?$")


def s16(v: int) -> int:
    return v - 0x10000 if v & 0x8000 else v


def s12(v: int) -> int:
    return v - 0x1000 if v & 0x800 else v


def s8(v: int) -> int:
    return v - 0x100 if v & 0x80 else v


@dataclass
class Calibration:
    T1: int; T2: int; T3: int
    P1: int; P2: int; P3: int; P4: int; P5: int; P6: int; P7: int; P8: int; P9: int
    H1: int; H2: int; H3: int; H4: int; H5: int; H6: int

    @classmethod
    def from_regs(cls, r: dict[int, int]) -> "Calibration":
        u16 = lambda a: r[a] | (r[a + 1] << 8)  # noqa: E731  little-endian
        return cls(
            T1=u16(0x88), T2=s16(u16(0x8A)), T3=s16(u16(0x8C)),
            P1=u16(0x8E), P2=s16(u16(0x90)), P3=s16(u16(0x92)), P4=s16(u16(0x94)),
            P5=s16(u16(0x96)), P6=s16(u16(0x98)), P7=s16(u16(0x9A)), P8=s16(u16(0x9C)),
            P9=s16(u16(0x9E)),
            H1=r[0xA1], H2=s16(u16(0xE1)), H3=r[0xE3],
            H4=s12((r[0xE4] << 4) | (r[0xE5] & 0x0F)),
            H5=s12((r[0xE6] << 4) | (r[0xE5] >> 4)),
            H6=s8(r[0xE7]),
        )


@dataclass
class Reading:
    temperature_c: float
    pressure_pa: float
    humidity_pct: float


def compensate_t(adc_t: int, c: Calibration) -> tuple[float, int]:
    """Returns (degrees C, t_fine)."""
    var1 = (((adc_t >> 3) - (c.T1 << 1)) * c.T2) >> 11
    var2 = (((((adc_t >> 4) - c.T1) * ((adc_t >> 4) - c.T1)) >> 12) * c.T3) >> 14
    t_fine = var1 + var2
    return ((t_fine * 5 + 128) >> 8) / 100.0, t_fine


def compensate_p(adc_p: int, t_fine: int, c: Calibration) -> float:
    """Returns pascals."""
    var1 = t_fine / 2.0 - 64000.0
    var2 = var1 * var1 * c.P6 / 32768.0
    var2 = var2 + var1 * c.P5 * 2.0
    var2 = var2 / 4.0 + c.P4 * 65536.0
    var1 = (c.P3 * var1 * var1 / 524288.0 + c.P2 * var1) / 524288.0
    var1 = (1.0 + var1 / 32768.0) * c.P1
    if var1 == 0:
        return 0.0
    p = 1048576.0 - adc_p
    p = (p - var2 / 4096.0) * 6250.0 / var1
    var1 = c.P9 * p * p / 2147483648.0
    var2 = p * c.P8 / 32768.0
    return p + (var1 + var2 + c.P7) / 16.0


def compensate_h(adc_h: int, t_fine: int, c: Calibration) -> float:
    """Returns %RH, clamped to 0-100."""
    h = t_fine - 76800.0
    h = (adc_h - (c.H4 * 64.0 + c.H5 / 16384.0 * h)) * (
        c.H2 / 65536.0 * (1.0 + c.H6 / 67108864.0 * h * (1.0 + c.H3 / 67108864.0 * h))
    )
    h = h * (1.0 - c.H1 * h / 524288.0)
    return min(max(h, 0.0), 100.0)


def decode(regs: dict[int, int], cal: Calibration) -> Reading:
    adc_p = (regs[0xF7] << 12) | (regs[0xF8] << 4) | (regs[0xF9] >> 4)
    adc_t = (regs[0xFA] << 12) | (regs[0xFB] << 4) | (regs[0xFC] >> 4)
    adc_h = (regs[0xFD] << 8) | regs[0xFE]
    t, t_fine = compensate_t(adc_t, cal)
    return Reading(t, compensate_p(adc_p, t_fine, cal), compensate_h(adc_h, t_fine, cal))


CAL_ADDRS = list(range(0x88, 0xA2)) + list(range(0xE1, 0xE8))


class Decoder:
    """Feed lines one at a time; returns a Reading whenever 0xFE arrives."""

    def __init__(self) -> None:
        self.regs: dict[int, int] = {}
        self.cal: Calibration | None = None
        self.chip_id: int | None = None
        self.nacks: list[int] = []

    def feed(self, line: str) -> Reading | None:
        m = LINE.match(line.strip().upper())
        if not m:
            return None
        addr, kind, value = int(m[1], 16), m[2], m[3]
        if kind == "!":
            self.nacks.append(addr)
            return None
        if kind == "<":
            return None
        self.regs[addr] = int(value, 16)
        if addr == 0xD0:
            self.chip_id = self.regs[addr]
        if self.cal is None and all(a in self.regs for a in CAL_ADDRS):
            self.cal = Calibration.from_regs(self.regs)
        if addr == 0xFE and self.cal is not None:
            return decode(self.regs, self.cal)
        return None
