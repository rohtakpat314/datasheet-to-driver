"""Register-level model of the Analog Devices ADXL345 accelerometer on SPI.

Command byte: bit 7 = R/W (1 = read), bit 6 = MB (multi-byte, auto-increment),
bits 5:0 = register address. SPI mode 3 (CPOL 1, CPHA 1), SCLK up to 5 MHz.

Covers the ID, a few control registers with their reset values, and the
read-only data block. Values are from the ADXL345 register map; acceleration
data is a fixed pattern for now.
"""

from __future__ import annotations

from spi_slave import SPITarget

DEVID = 0x00
OFSX, OFSY, OFSZ = 0x1E, 0x1F, 0x20
BW_RATE = 0x2C
POWER_CTL = 0x2D
DATA_FORMAT = 0x31
DATAX0 = 0x32  # DATAX0..DATAZ1 = 0x32..0x37
FIFO_CTL = 0x38

DEVID_VALUE = 0xE5
MAX_SCLK_HZ = 5_000_000

RESET_VALUES = {
    OFSX: 0x00, OFSY: 0x00, OFSZ: 0x00,
    BW_RATE: 0x0A,
    POWER_CTL: 0x00,
    DATA_FORMAT: 0x00,
    FIFO_CTL: 0x00,
}
WRITABLE = set(RESET_VALUES)

# Placeholder DATAX0..DATAZ1: x = +4, y = -2, z = +256 (about 1 g at full resolution).
RAW_DATA = [0x04, 0x00, 0xFE, 0xFF, 0x00, 0x01]


class ADXL345Model(SPITarget):
    def __init__(self, sclk, mosi, miso, cs_n, cpol: int = 1, cpha: int = 1, **kwargs) -> None:
        super().__init__(sclk, mosi, miso, cs_n, cpol, cpha, MAX_SCLK_HZ, **kwargs)
        self.regs = dict(RESET_VALUES)
        for i, value in enumerate(RAW_DATA):
            self.regs[DATAX0 + i] = value
        self.read = False
        self.multibyte = False
        self.pointer = 0

    def read_reg(self, reg: int) -> int:
        if reg == DEVID:
            return DEVID_VALUE
        return self.regs.get(reg, 0x00)

    def write_reg(self, reg: int, value: int) -> None:
        if reg in WRITABLE:
            self.regs[reg] = value
        # read-only and reserved registers ignore writes

    def begin(self) -> None:
        self.read = False

    def on_byte(self, value: int, index: int) -> int:
        if index == 0:
            self.read = bool(value & 0x80)
            self.multibyte = bool(value & 0x40)
            self.pointer = value & 0x3F
            if self.read:
                data = self.read_reg(self.pointer)
                self.log.append(f"read  0x{self.pointer:02x} -> 0x{data:02x}")
                return data
            return 0x00

        if self.read:
            # The byte just clocked out came from pointer; queue the next one.
            if self.multibyte:
                self.pointer = (self.pointer + 1) & 0x3F
            data = self.read_reg(self.pointer)
            self.log.append(f"read  0x{self.pointer:02x} -> 0x{data:02x}")
            return data

        self.log.append(f"write 0x{self.pointer:02x} <- 0x{value:02x}")
        self.write_reg(self.pointer, value)
        if self.multibyte:
            self.pointer = (self.pointer + 1) & 0x3F
        return 0x00
