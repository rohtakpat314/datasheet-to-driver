"""Score an extracted IR against a hand-built reference (PDR PR-1).

Every checkable fact counts once: each reference register's presence at its
address, name, access type and reset value; each reference field's bit range;
and each bus property the reference states. Accuracy = correct / checked.
Registers the model found that the reference doesn't list are reported, not
penalised (the reference skips calibration blocks and reserved space).
"""

from __future__ import annotations

import json
import re
from dataclasses import dataclass, field
from pathlib import Path

from .ir import RegisterMap, parse_hex


BIT_SUFFIX = re.compile(r"\s*(\[\d+(:\d+)?\]|<\d+(:\d+)?>)\s*$")


def norm_name(name: str) -> str:
    """Compare names ignoring case, punctuation and a trailing bit range,
    so "MOD[1:0]" and "MOD" are the same field."""
    return re.sub(r"[^0-9a-z]", "", BIT_SUFFIX.sub("", name).lower())


def as_int(value: str | None) -> int | None:
    if value is None:
        return None
    try:
        return parse_hex(value)
    except ValueError:
        return None


@dataclass
class Score:
    correct: int = 0
    total: int = 0
    mismatches: list[str] = field(default_factory=list)
    extra_registers: list[str] = field(default_factory=list)

    def check(self, ok: bool, what: str) -> None:
        self.total += 1
        if ok:
            self.correct += 1
        else:
            self.mismatches.append(what)

    @property
    def accuracy(self) -> float:
        return self.correct / self.total if self.total else 0.0


def load_reference(path: Path) -> dict:
    return json.loads(path.read_text(encoding="utf-8"))


def score(ir: RegisterMap, ref: dict) -> Score:
    s = Score()
    by_addr = {}
    for reg in ir.registers:
        a = as_int(reg.address)
        if a is not None:
            by_addr[a] = reg

    ref_addrs = set()
    for r in ref["registers"]:
        addr = parse_hex(r["address"])
        ref_addrs.add(addr)
        got = by_addr.get(addr)
        label = f"{r['name']} @ {r['address']}"
        s.check(got is not None, f"{label}: missing")
        if got is None:
            # Count the remaining checks for this register as wrong, so a
            # missing register costs as much as getting all of it wrong.
            for what in ("name", "access", "reset") + (("width",) if "width" in r else ()):
                s.check(False, f"{label}: {what} (register missing)")
            for f in r.get("fields", []):
                s.check(False, f"{label}.{f['name']}: bits (register missing)")
            continue
        s.check(norm_name(got.name) == norm_name(r["name"]), f"{label}: name {got.name!r}")
        s.check(got.access.value == r["access"], f"{label}: access {got.access.value}, expected {r['access']}")
        s.check(as_int(got.reset) == as_int(r.get("reset")), f"{label}: reset {got.reset}, expected {r.get('reset')}")
        if "width" in r:
            s.check(got.width == r["width"], f"{label}: width {got.width}, expected {r['width']}")
        fields = {norm_name(f.name): f for f in got.fields}
        for f in r.get("fields", []):
            gf = fields.get(norm_name(f["name"]))
            ok = gf is not None and (gf.msb, gf.lsb) == (f["msb"], f["lsb"])
            got_bits = f"[{gf.msb}:{gf.lsb}]" if gf else "missing"
            s.check(ok, f"{label}.{f['name']}: bits {got_bits}, expected [{f['msb']}:{f['lsb']}]")

    bus = ir.bus
    rb = ref.get("bus", {})
    if "protocols" in rb:
        s.check({p.value for p in bus.protocols} == set(rb["protocols"]), f"bus.protocols {[p.value for p in bus.protocols]}")
    if "i2c_addresses" in rb:
        got = {as_int(a) for a in bus.i2c_addresses}
        s.check(got == {parse_hex(a) for a in rb["i2c_addresses"]}, f"bus.i2c_addresses {bus.i2c_addresses}")
    if "spi_modes" in rb:
        s.check(set(bus.spi_modes) == set(rb["spi_modes"]), f"bus.spi_modes {bus.spi_modes}")
    for key in ("i2c_max_hz", "spi_max_hz", "spi_read_bit", "spi_read_is_one", "spi_multibyte_bit"):
        if key in rb:
            s.check(getattr(bus, key) == rb[key], f"bus.{key} {getattr(bus, key)}, expected {rb[key]}")

    s.extra_registers = [
        f"{reg.name} @ {reg.address}" for a, reg in sorted(by_addr.items()) if a not in ref_addrs
    ]
    return s
