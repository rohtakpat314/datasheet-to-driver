"""Register-level model of the Bosch BME280 on I2C.

Covers the control and ID registers the controller tests use. Values come from
the BME280 datasheet's memory map: chip_id 0x60 at 0xD0, soft reset by writing
0xB6 to 0xE0, ctrl_hum 0xF2, status 0xF3, ctrl_meas 0xF4, config 0xF5, and the
raw data block 0xF7-0xFE. Measurement data is a fixed pattern for now.
"""

from __future__ import annotations

from i2c_slave import I2CTarget

CHIP_ID = 0xD0
RESET = 0xE0
CTRL_HUM = 0xF2
STATUS = 0xF3
CTRL_MEAS = 0xF4
CONFIG = 0xF5

CHIP_ID_VALUE = 0x60
RESET_WORD = 0xB6

WRITABLE = {CTRL_HUM, CTRL_MEAS, CONFIG}

# Raw readings for press_msb..hum_lsb (0xF7-0xFE): adc_P = 415148, adc_T = 519888
# (Bosch's worked example), adc_H = 0x669C.
RAW_DATA = [0x65, 0x5A, 0xC0, 0x7E, 0xED, 0x00, 0x66, 0x9C]

# Calibration: T and P from Bosch's worked example (25.08 C, ~100653 Pa with the
# raw data above); H values are typical of real parts.
CALIBRATION = dict(
    T1=27504, T2=26435, T3=-1000,
    P1=36477, P2=-10685, P3=3024, P4=2855, P5=140, P6=-7, P7=15500, P8=-14600, P9=6000,
    H1=75, H2=362, H3=0, H4=313, H5=50, H6=30,
)


def calibration_bytes(c: dict[str, int]) -> dict[int, int]:
    """Lay calibration values out in the BME280 register map."""
    regs: dict[int, int] = {}

    def le16(addr: int, value: int) -> None:
        value &= 0xFFFF
        regs[addr], regs[addr + 1] = value & 0xFF, value >> 8

    for i, name in enumerate(["T1", "T2", "T3", "P1", "P2", "P3", "P4", "P5", "P6", "P7", "P8", "P9"]):
        le16(0x88 + 2 * i, c[name])
    regs[0xA0] = 0x00
    regs[0xA1] = c["H1"] & 0xFF
    le16(0xE1, c["H2"])
    regs[0xE3] = c["H3"] & 0xFF
    h4, h5 = c["H4"] & 0xFFF, c["H5"] & 0xFFF
    regs[0xE4] = h4 >> 4
    regs[0xE5] = ((h5 & 0x0F) << 4) | (h4 & 0x0F)
    regs[0xE6] = h5 >> 4
    regs[0xE7] = c["H6"] & 0xFF
    return regs


CAL_REGS = calibration_bytes(CALIBRATION)


class BME280Model(I2CTarget):
    def __init__(self, *args, **kwargs) -> None:
        super().__init__(*args, **kwargs)
        self.regs: dict[int, int] = {}
        self.soft_reset()

    def soft_reset(self) -> None:
        self.regs = {CTRL_HUM: 0x00, STATUS: 0x00, CTRL_MEAS: 0x00, CONFIG: 0x00}
        self.regs.update(CAL_REGS)
        for i, value in enumerate(RAW_DATA):
            self.regs[0xF7 + i] = value

    def read_reg(self, reg: int) -> int:
        if reg == CHIP_ID:
            return CHIP_ID_VALUE
        if reg == RESET:
            return 0x00
        return self.regs.get(reg, 0x00)

    def write_reg(self, reg: int, value: int) -> None:
        if reg == RESET:
            if value == RESET_WORD:
                self.soft_reset()
        elif reg in WRITABLE:
            self.regs[reg] = value
        # other registers are read-only: writes are ignored
