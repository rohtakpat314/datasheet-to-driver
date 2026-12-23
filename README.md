# Datasheet-to-driver

[![CI](https://github.com/rohtakpat314/datasheet-to-driver/actions/workflows/ci.yml/badge.svg?branch=main&event=push)](https://github.com/rohtakpat314/datasheet-to-driver/actions/workflows/ci.yml)

**Sensor datasheet PDF in, verified FPGA driver out.** Claude reads the register
map, citing a datasheet quote for every value. Plain code then generates
SystemVerilog and a C header, proves the driver in simulation, and builds an
iCE40 bitstream.

| Benchmark | Result |
| --- | --- |
| Datasheets | 5 from 5 vendors (Bosch, Analog Devices, ST, Microchip, TI) |
| Register facts correct | **563 / 563** |
| Quotes found in the PDF | 383 / 383 |
| Cost | about $0.65 and 1–2 minutes per datasheet |
| iCE40UP5K driver build | 6–8% of logic, 50–58 MHz (target: < 15%, ≥ 50 MHz) |

Details per chip: [BENCHMARK.md](BENCHMARK.md). Design review: [PDR](https://claude.ai/artifact/WpfuP34oSRqf5RAZHdZQK6).

## Quick start

Needs Python 3.10+ and [Icarus Verilog](https://bleyer.org/icarus/)
(`brew install icarus-verilog` / `apt install iverilog`). FPGA tools install with pip.

```bash
git clone https://github.com/rohtakpat314/datasheet-to-driver
cd datasheet-to-driver
python -m venv .venv
.venv/bin/pip install -e .      # Windows: .venv\Scripts\pip install -e .
```

Then, from the project folder (Windows: `.\d2d`; macOS/Linux: `.venv/bin/d2d`):

```bash
d2d doctor          # checks your setup and says how to fix anything missing
d2d build bme280    # generate, simulate and build a bundled chip: no API key needed
d2d report          # browse register maps, with each value linked to its datasheet page
```

### Your own chip

1. Put the datasheet in `datasheets/`.
2. Sign in to the Claude API: `ant auth login`, or set `ANTHROPIC_API_KEY` yourself.
3. Run `d2d build datasheets/mychip.pdf`.

This extracts the register map and drafts `drivers/mychip.json`, which reads the
ID register and streams the data registers. It then generates, simulates and
builds the driver, and prints PASS or FAIL.

To configure the chip, add writes by name to the spec, for example
`{"write": "CTRL_REG1", "fields": {"ODR": 5}}`. Then run `d2d build mychip`.
The rebuild makes no API call.

| Command | Does |
| --- | --- |
| `d2d doctor` | Checks Python, packages, Icarus, FPGA tools, API credentials |
| `d2d build <pdf or chip>` | Register map → spec → SystemVerilog + C header → simulation → bitstream |
| `d2d report` | HTML page per chip: registers, fields, quotes, links into the PDF |
| `d2d list` | Chips with an extracted register map |
| `d2d bench` | Accuracy against hand-checked references |

## How it works

```
datasheet.pdf ─▶ page finder ─▶ Claude (schema-constrained) ─▶ ir/<chip>.json
                                                                  │  quote check against the PDF text
                                                                  │  rule checks (overlaps, widths, resets)
drivers/<chip>.json (names only) ─────────────────────────────────┤
                                                                  ▼
                                   generated/<chip>/  program ROM .sv, regs .h, SPI wrapper
                                                                  ▼
                         cocotb simulation against a chip model built from the IR
                                                                  ▼
                                   Yosys + nextpnr ─▶ iCEBreaker bitstream
```

- **Claude fills in data, never HDL.** It produces the register map only; templates write the code.
- **Provenance is checked, not trusted.** Every value carries a verbatim quote that is searched for in the PDF text, and a quote that isn't found is flagged.
- **Specs use names only.** An unknown register or field, a write to a read-only register, or a value too wide for its field is an error.
- **Simulation is strict.** The chip model rejects illegal writes and enforces the datasheet's bus limits (SPI mode, clock rate).
- **Datasheet errors get reported, not copied.** Claude noted BME280 Table 31 mislabelling `hum_lsb` and ADXL345 p.31's "OFXZ" typo.

**Limits:** 8-bit registers only, so 16-bit chips like the TMP117 get a register
map and C header but no driver yet. Programs run at most 32 write/read/wait
steps, with no branching.

## Hardware (iCEBreaker)

The design prints every register access over the board's USB serial port, and
`host/monitor.py` decodes it, e.g. `25.08 C  1006.53 hPa  34.2 %RH`. LEDG blinks
with bus activity and LEDR lights on a NACK. Not yet tried on a real board.

| Bus | PMOD1A wiring |
| --- | --- |
| I2C | P1A1 = SCL, P1A2 = SDA, 3V3, GND. Needs 4.7–10 kΩ pull-ups (most breakouts have them). |
| SPI | P1A1 = CS, P1A2 = MOSI, P1A3 = MISO, P1A4 = SCLK, 3V3, GND |

Check pins against the official iCEBreaker PCF before powering up.

```powershell
iceprog build\icebreaker_bme280_generated\top_icebreaker.bin   # or openFPGALoader
.\.venv\Scripts\python.exe host\monitor.py COM5
```

On Windows, flashing needs the WinUSB driver (Zadig) on the FTDI chip's
interface 0 only. Interface 1 is the serial port.

## Layout and tests

| Folder | Contents |
| --- | --- |
| `extract/` | Page finder, Claude call, IR schema, quote check, scoring |
| `gen/` | Spec compiler, SystemVerilog/C generators, spec drafter |
| `rtl/` | I2C and SPI register masters, sequencer, UART, board tops |
| `sim/` | cocotb tests, bus models, IR-driven chip models |
| `d2d/` | Command-line tool and HTML report |
| `ir/`, `references/`, `drivers/`, `generated/` | Extracted maps, hand-checked answers, specs, output |

```bash
pytest extract gen host sim     # 82 offline tests: no API calls or PDFs needed
```

Both bus masters share one register-access port: `req`, `we`, `addr[7:0]`,
`wdata[7:0]` in; `rdata[7:0]`, `ack`, `err` (I2C NACK), `busy` out.
