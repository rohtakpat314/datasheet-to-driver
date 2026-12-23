"""Draft a starting driver spec from an IR, so a new user never starts from a
blank file. The draft only reads: it checks the ID register once and then
streams the measurement registers. Writes that switch a chip on are
chip-specific, so the draft leaves `init` writes for the user to add and says
which configuration registers exist.
"""

from __future__ import annotations

import re

from extract.ir import Access, parse_hex

from .regmap import RegMap

ID_WORDS = ("who_am_i", "whoami", "devid", "device_id", "chip_id", "id", "part_id", "manufacturer_id")
DATA_WORDS = ("out", "data", "temp", "press", "hum", "result", "gpio", "accel", "gyro", "mag", "adc")


def _norm(name: str) -> str:
    return re.sub(r"[^0-9a-z_]", "", name.lower())


def _id_register(rm: RegMap):
    regs = [r for r in rm.registers() if r.access != Access.wo]
    for word in ID_WORDS:
        for r in regs:
            n = _norm(r.name)
            if n == word or n.endswith("_" + word) or n.startswith(word + "_") or n.replace("_", "") == word.replace("_", ""):
                return r
    return None


def _data_block(rm: RegMap) -> tuple[str, str] | None:
    """The longest run of consecutive read-only measurement registers."""
    def candidates(accesses):
        return [r for r in rm.registers() if r.access in accesses and r.width in (8, 16)
                and any(w in _norm(r.name) for w in DATA_WORDS) and ".." not in r.name]
    # Read-only measurement registers first; else readable port registers (e.g. GPIO).
    regs = candidates({Access.ro}) or candidates({Access.rw})
    best: list = []
    run: list = []
    for r in regs:
        if run and parse_hex(r.address) == parse_hex(run[-1].address) + 1 and r.width == run[-1].width:
            run.append(r)
        else:
            run = [r]
        if len(run) >= len(best):  # ties: the later block, usually the main outputs
            best = list(run)
    if not best:
        return None
    return best[0].name, best[-1].name


def draft_spec(rm: RegMap, ir_rel: str, bus: str | None = None) -> dict:
    protocols = [p.value for p in rm.ir.bus.protocols]
    bus = bus or ("i2c" if "i2c" in protocols else protocols[0])
    spec: dict = {"chip": rm.chip, "ir": ir_rel, "bus": bus}
    if bus == "i2c" and rm.ir.bus.i2c_addresses:
        spec["i2c_address"] = rm.ir.bus.i2c_addresses[0]
    spec["startup_ms"] = 20
    init = []
    ident = _id_register(rm)
    if ident is not None:
        init.append({"read": ident.name})
    spec["init"] = init
    block = _data_block(rm)
    if block:
        first, last = block
        spec["loop"] = [{"read": first, "through": last}] if first != last else [{"read": first}]
    else:
        spec["loop"] = [{"read": ident.name}] if ident is not None else []
    spec["period_ms"] = 100
    config = [r.name for r in rm.registers() if r.access == Access.rw and r.fields]
    spec["_todo"] = ("Drafted automatically. Add writes to 'init' to configure the chip, e.g. "
                     '{"write": "<register>", "fields": {"<field>": 1}}. Configurable registers: '
                     + ", ".join(config[:12]) + (" ..." if len(config) > 12 else ""))
    return spec
