"""Load an IR file and look registers and fields up by name.

Generators never hard-code addresses or bit positions: everything resolves
through this class, so a driver is only as right as the extracted IR, and a
name that isn't in the IR is an error rather than a silent guess.
"""

from __future__ import annotations

import re
from pathlib import Path

from extract.ir import Access, FieldDef, Register, RegisterMap, check_ir, parse_hex


class RegMapError(ValueError):
    pass


def read_json_model(model, path: Path, what: str):
    """Load a pydantic model from a JSON file; any problem becomes one RegMapError
    that says which file and which field, with no traceback."""
    from pydantic import ValidationError
    path = Path(path)
    try:
        text = path.read_text(encoding="utf-8")
    except FileNotFoundError:
        raise RegMapError(f"{what} {path} not found") from None
    except UnicodeDecodeError:
        raise RegMapError(f"{what} {path} is not UTF-8 text") from None
    try:
        return model.model_validate_json(text)
    except ValidationError as e:
        problems = []
        for err in e.errors()[:5]:
            where = ".".join(str(x) for x in err["loc"]) or "file"
            if err["type"] == "json_invalid":
                problems.append(f"not valid JSON ({err['ctx'].get('error', err['msg'])})")
            else:
                problems.append(f"{where}: {err['msg']}")
        more = f" (+{e.error_count() - 5} more)" if e.error_count() > 5 else ""
        raise RegMapError(f"{what} {path}: " + "; ".join(problems) + more) from None


def norm(name: str) -> str:
    return re.sub(r"[^0-9a-z]", "", name.lower())


def norm_field(name: str) -> str:
    """Field names as some datasheets print them, e.g. MOD[1:0], match plain MOD."""
    return norm(re.sub(r"\s*[\[<]\d+(?::\d+)?[\]>]\s*$", "", name))


def parse_value(value: int | str) -> int:
    """Accept 3, "3", "0x3" or "0b11"."""
    if isinstance(value, int):
        return value
    v = value.strip().lower()
    if v.startswith("0b"):
        return int(v[2:], 2)
    if v.startswith("0x"):
        return int(v[2:], 16)
    return int(v)


class RegMap:
    def __init__(self, ir: RegisterMap, strict: bool = True):
        problems = check_ir(ir)
        if strict and problems:
            raise RegMapError("IR failed rule checks:\n  " + "\n  ".join(problems))
        self.ir = ir
        self._by_name: dict[str, Register] = {}
        self._by_addr: dict[int, Register] = {}
        for reg in ir.registers:
            self._by_name[norm(reg.name)] = reg
            self._by_addr[parse_hex(reg.address)] = reg

    @classmethod
    def load(cls, path: Path, strict: bool = True) -> "RegMap":
        return cls(read_json_model(RegisterMap, path, "register map"), strict=strict)

    @property
    def chip(self) -> str:
        return self.ir.chip

    def registers(self) -> list[Register]:
        return sorted(self.ir.registers, key=lambda r: parse_hex(r.address))

    def reg(self, name: str) -> Register:
        try:
            return self._by_name[norm(name)]
        except KeyError:
            known = ", ".join(r.name for r in self.registers())
            raise RegMapError(f"{self.chip} has no register {name!r} (known: {known})") from None

    def addr(self, name: str) -> int:
        return parse_hex(self.reg(name).address)

    def at(self, addr: int) -> Register | None:
        return self._by_addr.get(addr)

    def field(self, reg_name: str, field_name: str) -> FieldDef:
        reg = self.reg(reg_name)
        for f in reg.fields:
            if norm(f.name) == norm(field_name):
                return f
        for f in reg.fields:
            if norm_field(f.name) == norm_field(field_name):
                return f
        known = ", ".join(f.name for f in reg.fields) or "none"
        raise RegMapError(f"{reg.name} has no field {field_name!r} (fields: {known})")

    def encode(self, reg_name: str, fields: dict[str, int | str]) -> int:
        """Register byte with the named fields set and every other bit 0."""
        reg = self.reg(reg_name)
        if reg.access == Access.ro:
            raise RegMapError(f"{reg.name} is read-only")
        value = 0
        for fname, fval in fields.items():
            f = self.field(reg_name, fname)
            v = parse_value(fval)
            width = f.msb - f.lsb + 1
            if not 0 <= v < (1 << width):
                raise RegMapError(f"{reg.name}.{f.name}: value {v} does not fit in {width} bits")
            if f.access == Access.ro:
                raise RegMapError(f"{reg.name}.{f.name} is read-only")
            value |= v << f.lsb
        return value
