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
MAX_ARG = 255


@dataclass
class Op:
    kind: str
    addr: int
    arg: int
    comment: str = ""


@dataclass
class Program:
    chip: str
    ops: list[Op]
    loop_start: int


def _check_width(rm: RegMap, name: str) -> None:
    reg = rm.reg(name)
    if reg.width != 8:
        raise RegMapError(
            f"{reg.name} is a {reg.width}-bit register; generated drivers support 8-bit registers only "
            f"so far. The register map itself is fine: see ir/{rm.chip.lower()}.json and the C header.")


def _resolve_step(step: Step, rm: RegMap, wait_unit_ms: float) -> list[Op]:
    if isinstance(step, (WriteStep, ReadStep)):
        _check_width(rm, step.write if isinstance(step, WriteStep) else step.read)
        if isinstance(step, ReadStep) and step.through:
            _check_width(rm, step.through)
    if isinstance(step, WriteStep):
        if step.value is not None and step.fields:
            raise RegMapError(f"write {step.write}: give fields or value, not both")
        value = parse_value(step.value) if step.value is not None else rm.encode(step.write, step.fields)
        what = ", ".join(f"{k}={v}" for k, v in step.fields.items()) or f"0x{value:02X}"
        return [Op(WR, rm.addr(step.write), value, f"{rm.reg(step.write).name}: {what}")]
    if isinstance(step, ReadStep):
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
        ops = []
        for off in range(0, count, MAX_ARG):
            n = min(MAX_ARG, count - off)
            ops.append(Op(RD, start + off, n, f"{what} ({n} byte{'s' if n > 1 else ''})"))
        return ops
    return _waits(step.wait_ms, wait_unit_ms, "wait")


def _waits(ms: float, unit_ms: float, why: str) -> list[Op]:
    units = round(ms / unit_ms)
    ops = []
    while units > 0:
        n = min(MAX_ARG, units)
        ops.append(Op(WT, 0, n, f"{why}: {n * unit_ms:g} ms"))
        units -= n
    return ops


def compile_program(spec: DriverSpec, rm: RegMap, wait_unit_ms: float = 4.0, max_ops: int = 32) -> Program:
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
        raise RegMapError(f"program needs {len(ops)} ops; the sequencer ROM holds {max_ops}")
    return Program(spec.chip, ops, loop_start)
