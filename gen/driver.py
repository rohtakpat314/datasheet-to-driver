"""Driver spec: what the driver should do, in register and field names only.

The IR says what the chip's registers are; the spec says which to configure
and read. Addresses, bit positions and values never appear here: they all
come from the IR, so the same spec format works for any extracted chip.

    {
      "chip": "BME280",
      "ir": "../ir/bme280.json",
      "bus": "i2c",
      "i2c_address": "0x76",
      "startup_ms": 20,
      "init": [
        {"write": "ctrl_hum",  "fields": {"osrs_h": 1}},
        {"read": "id"},
        {"read": "calib00..calib25", "count": 26}
      ],
      "loop": [{"read": "press_msb", "through": "hum_lsb"}],
      "period_ms": 1000
    }
"""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path
from typing import Literal, Optional, Union

from pydantic import BaseModel, Field

from .regmap import RegMap, RegMapError, parse_value


class WriteStep(BaseModel):
    write: str = Field(description="register name")
    fields: dict[str, Union[int, str]] = Field(default_factory=dict)
    value: Optional[Union[int, str]] = Field(None, description="whole-register value instead of fields")


class ReadStep(BaseModel):
    read: str = Field(description="first register name")
    count: Optional[int] = None
    through: Optional[str] = Field(None, description="last register name of a burst read")


class WaitStep(BaseModel):
    wait_ms: float


Step = Union[WriteStep, ReadStep, WaitStep]


class DriverSpec(BaseModel):
    model_config = {"extra": "ignore"}  # allows notes such as "_todo" in drafted specs

    chip: str
    ir: str
    bus: Literal["i2c", "spi"]
    i2c_address: Optional[str] = None
    spi_mode: Optional[int] = Field(None, description="SPI mode 0-3; default: 3 if supported, else the first listed")
    spi_hz: Optional[int] = Field(None, description="SCLK rate; default: 1 MHz or the datasheet maximum if lower")
    startup_ms: float = 0
    init: list[Step] = Field(default_factory=list)
    loop: list[Step] = Field(default_factory=list)
    period_ms: float = 1000

    @classmethod
    def load(cls, path: Path) -> "DriverSpec":
        return cls.model_validate_json(Path(path).read_text(encoding="utf-8"))

    def ir_path(self, spec_path: Path) -> Path:
        return (Path(spec_path).parent / self.ir).resolve()


# --- compile to sequencer ops ------------------------------------------------

WR, RD, WT, JP = "WR", "RD", "WT", "JP"
MAX_COUNT = 255          # registers per READ op (8-bit count field)
MAX_WAIT = 65535         # units per WAIT op (16-bit arg)
MAX_OPS = 256            # sequencer program steps (8-bit PC)
WIDTHS = (8, 16)         # register widths the bus masters can move


@dataclass
class Op:
    kind: str
    addr: int
    arg: int
    comment: str = ""
    wide: bool = False   # 16-bit accesses


@dataclass
class Program:
    chip: str
    ops: list[Op]
    loop_start: int


def _width(rm: RegMap, name: str) -> int:
    reg = rm.reg(name)
    if reg.width not in WIDTHS:
        raise RegMapError(
            f"{reg.name} is a {reg.width}-bit register; generated drivers support 8- and 16-bit registers. "
            f"The register map itself is fine: see ir/{rm.chip.lower()}.json and the C header.")
    return reg.width


def _range_width(rm: RegMap, start: int, count: int, what: str) -> int:
    """All listed registers in a read range must have the same width."""
    widths = {r.width for a in range(start, start + count) if (r := rm.at(a)) is not None}
    if len(widths) > 1:
        raise RegMapError(f"read {what}: mixes {' and '.join(f'{w}-bit' for w in sorted(widths))} registers; "
                          f"split it into one read per width")
    return widths.pop() if widths else 8


def wire_value(rm: RegMap, value: int, width: int) -> int:
    """Value as the bus master sends it: first byte on the wire in the high half."""
    if width == 16 and rm.ir.bus.byte_order == "lsb_first":
        return ((value & 0xFF) << 8) | (value >> 8)
    return value


def _resolve_step(step: Step, rm: RegMap, wait_unit_ms: float) -> list[Op]:
    if isinstance(step, WriteStep):
        width = _width(rm, step.write)
        if step.value is not None and step.fields:
            raise RegMapError(f"write {step.write}: give fields or value, not both")
        if step.value is not None:
            if rm.reg(step.write).access.value == "ro":
                raise RegMapError(f"{rm.reg(step.write).name} is read-only")
            value = parse_value(step.value)
            if not 0 <= value < 1 << width:
                raise RegMapError(f"write {rm.reg(step.write).name}: value {value} does not fit in {width} bits")
        else:
            value = rm.encode(step.write, step.fields)
        digits = width // 4
        what = ", ".join(f"{k}={v}" for k, v in step.fields.items()) or f"0x{value:0{digits}X}"
        return [Op(WR, rm.addr(step.write), wire_value(rm, value, width), f"{rm.reg(step.write).name}: {what}",
                   wide=width == 16)]
    if isinstance(step, ReadStep):
        _width(rm, step.read)
        if step.through:
            _width(rm, step.through)
        start = rm.addr(step.read)
        if step.through is not None:
            if step.count is not None:
                raise RegMapError(f"read {step.read}: give count or through, not both")
            end = rm.addr(step.through)
            if end < start:
                raise RegMapError(f"read {step.read} through {step.through}: end is before start")
            count = end - start + 1
            what = f"{rm.reg(step.read).name}..{rm.reg(step.through).name}"
        else:
            count = step.count or 1
            what = rm.reg(step.read).name
        if count < 1:
            raise RegMapError(f"read {step.read}: count must be at least 1")
        width = _range_width(rm, start, count, what)
        unit = "byte" if width == 8 else "word"
        ops = []
        for off in range(0, count, MAX_COUNT):
            n = min(MAX_COUNT, count - off)
            ops.append(Op(RD, start + off, n, f"{what} ({n} {unit}{'s' if n > 1 else ''})", wide=width == 16))
        return ops
    return _waits(step.wait_ms, wait_unit_ms, "wait")


def _waits(ms: float, unit_ms: float, why: str) -> list[Op]:
    units = round(ms / unit_ms)
    ops = []
    while units > 0:
        n = min(MAX_WAIT, units)
        ops.append(Op(WT, 0, n, f"{why}: {n * unit_ms:g} ms"))
        units -= n
    return ops


def compile_program(spec: DriverSpec, rm: RegMap, wait_unit_ms: float = 4.0, max_ops: int = MAX_OPS) -> Program:
    if spec.bus == "i2c" and spec.i2c_address is not None:
        addrs = [parse_value(a) for a in rm.ir.bus.i2c_addresses]
        if addrs and parse_value(spec.i2c_address) not in addrs:
            raise RegMapError(f"I2C address {spec.i2c_address} is not one the datasheet lists: {rm.ir.bus.i2c_addresses}")
    ops = _waits(spec.startup_ms, wait_unit_ms, "power-up settle")
    for step in spec.init:
        ops += _resolve_step(step, rm, wait_unit_ms)
    loop_start = len(ops)
    for step in spec.loop:
        ops += _resolve_step(step, rm, wait_unit_ms)
    ops += _waits(spec.period_ms, wait_unit_ms, "sample period")
    ops.append(Op(JP, 0, loop_start, "repeat loop"))
    if len(ops) > max_ops:
        raise RegMapError(f"program needs {len(ops)} steps; the sequencer holds {max_ops}. "
                          f"Merge reads of neighbouring registers with 'through', or drop steps")
    return Program(spec.chip, ops, loop_start)
