"""Register-map intermediate representation (IR).

The same Pydantic models are the structured-output schema the model fills in
and the format that generators read. Addresses and values are hex strings
("0xD0") so the model never has to choose a number base.

check_ir() applies deterministic rules that catch common extraction mistakes.
"""

from __future__ import annotations

import re
from enum import Enum
from typing import Literal, Optional

from pydantic import BaseModel, Field

HEX = re.compile(r"^0x[0-9A-Fa-f]+$")


class Access(str, Enum):
    ro = "ro"
    rw = "rw"
    wo = "wo"


class Protocol(str, Enum):
    i2c = "i2c"
    spi = "spi"


class Source(BaseModel):
    """Where a value came from. The quote is checked against the PDF text."""

    page: Optional[int] = Field(None, description="1-based PDF page number the value appears on")
    quote: str = Field(description="Short verbatim snippet from the datasheet supporting the value, copied exactly")


class EnumValue(BaseModel):
    value: str = Field(description="Field value in binary or hex, e.g. '0b101' or '0x3'")
    meaning: str


class FieldDef(BaseModel):
    name: str = Field(description="Field name exactly as the datasheet writes it")
    msb: int = Field(description="Highest bit index of the field")
    lsb: int = Field(description="Lowest bit index of the field")
    access: Access
    description: str
    values: list[EnumValue] = Field(default_factory=list, description="Named values, if the datasheet lists them")
    source: Source


class Register(BaseModel):
    name: str = Field(description="Register name exactly as the datasheet writes it")
    address: str = Field(description="Register address as hex, e.g. '0xF4'")
    width: int = Field(description="Register width in bits, usually 8")
    access: Access
    reset: Optional[str] = Field(None, description="Reset value as hex, or null if the datasheet gives none")
    description: str
    fields: list[FieldDef] = Field(default_factory=list, description="Bit fields; empty if the register is one whole value")
    source: Source


class Bus(BaseModel):
    protocols: list[Protocol]
    i2c_addresses: list[str] = Field(default_factory=list, description="7-bit I2C addresses as hex, e.g. ['0x76', '0x77']")
    i2c_max_hz: Optional[int] = None
    spi_modes: list[int] = Field(default_factory=list, description="Supported SPI modes 0-3")
    spi_max_hz: Optional[int] = None
    spi_read_bit: Optional[int] = Field(None, description="Bit of the SPI command byte that selects read/write, e.g. 7")
    spi_read_is_one: Optional[bool] = Field(None, description="True if that bit is 1 for a read")
    spi_multibyte_bit: Optional[int] = Field(None, description="Bit of the command byte that enables auto-increment, if any")
    spi_address_bits: Optional[int] = Field(None, description="Number of address bits in the SPI command byte")
    byte_order: Literal["msb_first", "lsb_first"] = Field(
        "msb_first", description="Byte order on the bus for registers wider than 8 bits")
    source: Source


class RegisterMap(BaseModel):
    chip: str
    vendor: str
    bus: Bus
    registers: list[Register]
    notes: list[str] = Field(default_factory=list, description="Anything ambiguous or contradictory in the datasheet")


# --- Deterministic checks -------------------------------------------------


def parse_hex(value: str) -> int:
    if not HEX.match(value.strip()):
        raise ValueError(f"not a hex string: {value!r}")
    return int(value, 16)


def check_ir(ir: RegisterMap) -> list[str]:
    """Return a list of problems; empty means the IR passed every rule."""
    problems: list[str] = []
    seen: dict[int, str] = {}

    for a in ir.bus.i2c_addresses:
        try:
            if parse_hex(a) > 0x7F:
                problems.append(f"I2C address {a} is wider than 7 bits")
        except ValueError as e:
            problems.append(f"bus: {e}")
    for m in ir.bus.spi_modes:
        if m not in (0, 1, 2, 3):
            problems.append(f"SPI mode {m} is not 0-3")

    for reg in ir.registers:
        where = f"{reg.name}"
        try:
            addr = parse_hex(reg.address)
        except ValueError as e:
            problems.append(f"{where}: {e}")
            continue
        if addr in seen:
            problems.append(f"{where}: address {reg.address} also used by {seen[addr]}")
        seen[addr] = reg.name
        if reg.width not in (8, 16, 32):
            problems.append(f"{where}: unusual width {reg.width}")
        if reg.reset is not None:
            try:
                if parse_hex(reg.reset) >= 1 << reg.width:
                    problems.append(f"{where}: reset {reg.reset} does not fit in {reg.width} bits")
            except ValueError as e:
                problems.append(f"{where}: {e}")

        used = 0
        for f in reg.fields:
            if f.msb < f.lsb:
                problems.append(f"{where}.{f.name}: msb {f.msb} < lsb {f.lsb}")
                continue
            if f.msb >= reg.width:
                problems.append(f"{where}.{f.name}: bit {f.msb} outside {reg.width}-bit register")
            mask = ((1 << (f.msb - f.lsb + 1)) - 1) << f.lsb
            if used & mask:
                problems.append(f"{where}.{f.name}: bits [{f.msb}:{f.lsb}] overlap another field")
            used |= mask
            if reg.access == Access.ro and f.access != Access.ro:
                problems.append(f"{where}.{f.name}: writable field in a read-only register")
    return problems
