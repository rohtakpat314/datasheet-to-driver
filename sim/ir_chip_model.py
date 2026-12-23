"""I2C chip model built from an extracted IR: no hand-written model needed.

Registers start at their reset values. Writes follow the IR's access types:
read-only registers ignore writes, write-only registers read back 0, and only
the bits of writable fields change. Writes the datasheet doesn't allow (to a
read-only, reserved or unlisted register) are recorded in `violations`, so a
generated driver that pokes the wrong register fails its test.

`data` overrides read values, e.g. calibration bytes or a measurement, so the
same model can feed a decoder with realistic numbers.
"""

from __future__ import annotations

import json
from pathlib import Path

from i2c_slave import I2CTarget


def _hex(v: str) -> int:
    return int(v, 16)


class IRChipModel(I2CTarget):
    def __init__(self, *args, ir_path: Path, data: dict[int, int] | None = None, **kwargs) -> None:
        super().__init__(*args, **kwargs)
        ir = json.loads(Path(ir_path).read_text())
        self.chip = ir["chip"]
        self.access: dict[int, str] = {}
        self.write_mask: dict[int, int] = {}
        self.reset: dict[int, int] = {}
        self.names: dict[int, str] = {}
        for reg in ir["registers"]:
            a = _hex(reg["address"])
            self.names[a] = reg["name"]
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
        if value & ~mask & 0xFF:
            self.violations.append(
                f"write 0x{value:02X} to {self.names[reg]} sets bits outside writable fields (mask 0x{mask:02X})")
        self.regs[reg] = (self.regs.get(reg, 0) & ~mask) | (value & mask)
