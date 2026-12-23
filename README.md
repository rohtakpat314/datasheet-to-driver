# Datasheet-to-driver

[![CI](https://github.com/rohtakpat314/datasheet-to-driver/actions/workflows/ci.yml/badge.svg?branch=main&event=push)](https://github.com/rohtakpat314/datasheet-to-driver/actions/workflows/ci.yml)

**Drop in a sensor datasheet PDF, get a verified FPGA driver.** Claude reads the
register map (every value backed by a quote checked against the PDF), and
plain code generates SystemVerilog, a C header, a simulation that proves the
driver works, and an iCE40 bitstream.

5 datasheets from 5 vendors: **563 / 563 register facts correct**, 383 / 383
quotes verified, about $0.65 per datasheet. See [BENCHMARK.md](BENCHMARK.md).

## Quick start

```bash
git clone https://github.com/rohtakpat314/datasheet-to-driver
cd datasheet-to-driver
python -m venv .venv
.venv/Scripts/activate        # macOS/Linux: source .venv/bin/activate
pip install -e .
d2d doctor                    # checks everything, tells you how to fix what's missing
d2d build bme280              # uses the included register map: no API key needed
d2d report                    # opens the register maps with datasheet quotes and page links
```

On Windows you can skip activating and run `.\d2d build bme280` from the project folder.
Needs Python 3.10+ and [Icarus Verilog](https://bleyer.org/icarus/) (`brew install icarus-verilog`,
`apt install iverilog`). The FPGA tools install with pip.

**Your own chip:** put its datasheet in `datasheets/`, sign in to the Claude API
(`ant auth login`, or set `ANTHROPIC_API_KEY` yourself), then

```bash
d2d build datasheets/mychip.pdf
```

That extracts the register map, drafts a driver spec (read the ID register,
stream the data registers), generates, simulates and builds, and ends with a
pass/fail summary. To configure the chip, add writes to `drivers/mychip.json`
by register and field name (the draft lists the configurable registers) and
run `d2d build mychip` again; no API call the second time.

| Command | What it does |
| --- | --- |
| `d2d doctor` | Checks Python, packages, Icarus, FPGA tools and API credentials |
| `d2d build <pdf or chip>` | Register map, spec, generate, simulate, bitstream |
| `d2d report` | HTML page per chip: registers, fields, quotes, links into the PDF |
| `d2d list` | Chips with an extracted register map |
| `d2d bench` | Accuracy against hand-checked references (BENCHMARK.md) |

Limits today: 8-bit registers (16-bit chips such as the TMP117 get a register
map and C header, not a driver yet), up to 32 sequencer steps, and fixed
write/read/wait programs with no branching.

Design review: https://claude.ai/artifact/WpfuP34oSRqf5RAZHdZQK6
## Headline result

From two vendors' datasheet PDFs, with no hand-written addresses, bit
positions or bus settings:

| Check | Bosch BME280 (I2C) | Analog Devices ADXL345 (SPI) |
| --- | --- | --- |
| Register map extracted by Claude vs hand-checked reference | 70 / 70 facts correct | 140 / 140 facts correct |
| Quotes backing each value found in the PDF text | 36 / 36 | 93 / 93 |
| Bus settings derived from the IR | I2C address 0x76 | SPI mode 3, read flag 0x80, address mask 0x3F, 5 MHz max |
| Generated driver in simulation against an IR-built chip model | all bus traffic as specified, no illegal writes, decodes 25.08 C | same, with SCLK limit enforced; decodes x/y/z in g |
| iCE40UP5K bitstream from the generated driver | bit-identical to the hand-written build; 400 LCs, 50.8 MHz | 306 LCs (5.8%), 54.0 MHz |
| PDR PR-1 (>= 95% field accuracy) and PR-3 (>= 50 MHz, < 15% LUTs) | pass | pass |

The generated BME280 program ROM is also op-for-op identical to the one
written by hand in phase 1. Extraction cost about $0.50 per datasheet.

Datasheet errors Claude flagged in its notes instead of copying: BME280 Table 31
names the 0xFE field `temp_lsb` (memory map: `hum_lsb`) and gives the xlsb
fields as bits [3:0] (they sit in 7:4); ADXL345 page 31 says "OFXZ" for OFSZ.
```
datasheets/bme280.pdf --(python -m extract)--> ir/bme280.json
drivers/bme280.json + ir/bme280.json --(python -m gen)--> generated/bme280/{bme280_program.sv, bme280_regs.h}
```

## Status: phase 1, bus cores by hand

Phase 1 builds the hand-written, verified bus masters that generated code plugs
into:

| Bus | Master | Test chip model | Tests |
| --- | --- | --- | --- |
| I2C | `i2c_reg_master` | Bosch BME280 | 9 |
| SPI | `spi_reg_master` (any mode) | Analog Devices ADXL345 | 8, run in all 4 SPI modes |

The SPI model also checks the bus against the ADXL345's limits: SCLK idle
level when CS falls, 16 bits per frame, and SCLK at or below 5 MHz.

## Layout

```
rtl/i2c/
  i2c_byte_engine.sv   open-drain I2C bit/byte engine (START, STOP, WRITE, READ)
  i2c_reg_master.sv    single-register read/write over I2C (the PDR's register-access port)
rtl/spi/
  spi_reg_master.sv    single-register read/write over SPI; mode and command-byte
                       layout (READ_FLAG, WRITE_FLAG, ADDR_MASK) are parameters
sim/
  tb_i2c.sv, tb_spi.sv test tops
  reg_port.py          drives the shared register-access port
  i2c_slave.py         generic cocotb I2C target model
  spi_slave.py         generic cocotb SPI target model with bus-limit checks
  bme280_model.py      BME280 registers on the I2C target
  adxl345_model.py     ADXL345 registers on the SPI target
  test_i2c_master.py   I2C tests
  test_spi_master.py   SPI tests
  test_runner.py       pytest entry points (Icarus builds, one per SPI mode)
```

## Phase 2: register-map extraction from datasheet PDFs

```
datasheet PDF -> find register/interface pages -> Claude (structured output) -> IR
                                                       |
             quote check against PDF text <------------+---> rule checks ---> score vs reference
```

| Part | File |
| --- | --- |
| IR schema (also the structured-output schema) and rule checks | `extract/ir.py` |
| Page finder and PDF subsetting | `extract/pdf_pages.py` |
| Claude API call (`claude-opus-5-5`, streamed, schema-constrained) | `extract/extractor.py` |
| Quote verification and page correction | `extract/provenance.py` |
| Scoring against a reference | `extract/score.py` |
| Hand-written references (not yet checked against the PDFs) | `references/*.json` |

Design choices:
- The model only fills in the IR; it never writes HDL. Templates will.
- Every value carries a verbatim quote. `provenance.py` searches the PDF text
  for it and corrects the page number, so provenance is checked rather than
  trusted. Values whose quote can't be found are flagged for review.
- Deterministic rules catch overlapping fields, out-of-range bits, duplicate
  addresses, reset values that don't fit, and 8-bit I2C addresses.
- Server-side refusal fallback is on (`fallbacks="default"`); a datasheet is
  unlikely to trip it, and it costs nothing unless it does.

### Run it

1. Authenticate with the Claude API, either `ant auth login` (browser sign-in to
   a Claude Console account) or by setting `ANTHROPIC_API_KEY` yourself.
2. Put datasheet PDFs in `datasheets/` (they are git-ignored), e.g. the BME280
   datasheet from Bosch Sensortec and the ADXL345 datasheet from Analog Devices.
3. Run:

```powershell
.\.venv\Scripts\python.exe -m extract datasheets\bme280.pdf --chip BME280 --reference references\bme280.json
```

Output: `ir/bme280.json` (the IR) and `ir/bme280.report.json` (quote checks,
rule problems, score, token usage). Each run is a paid API call; with about 30
pages sent, expect very roughly $0.50-$1.50 per datasheet.

Offline tests (no API calls): `.\.venv\Scripts\python.exe -m pytest extract`

## Phase 3: generating drivers from the IR

A driver spec (`drivers/<chip>.json`) says what the driver does using register
and field names only; every address, bit position and value is resolved from
the extracted IR, and an unknown name, a read-only target or a value that
doesn't fit its field is an error.

| Part | File |
| --- | --- |
| IR loader, name lookup, field encoding | `gen/regmap.py` |
| Driver spec and compiler to sequencer ops | `gen/driver.py` |
| Program ROM generator (SystemVerilog) | `gen/sv_program.py` |
| C header generator | `gen/c_header.py` |
| SPI mode, command-byte flags and `<chip>_system` wrapper from the IR | `gen/spi_bus.py` |
| Chip models built from the IR, I2C and SPI (flag illegal writes, SPI bus limits) | `sim/ir_chip_model.py` |
| Spec-driven system test for any generated driver | `sim/test_generated.py` |
| SPI board top and pins | `rtl/boards/icebreaker/top_icebreaker_spi.sv`, `constraints/icebreaker_spi.pcf` |

```powershell
.\.venv\Scripts\python.exe -m gen drivers\bme280.json drivers\adxl345.json
.\.venv\Scripts\python.exe scripts\build_icebreaker.py --generated bme280
.\.venv\Scripts\python.exe scripts\build_icebreaker.py --generated adxl345
```

SPI wiring (PMOD1A, standard SPI PMOD order): P1A1 = CS, P1A2 = MOSI (SDA/SDI),
P1A3 = MISO (SDO), P1A4 = SCLK, plus 3V3 and GND. Pin numbers are from memory
of the board; check them against the official iCEBreaker PCF first.

Before a datasheet is extracted, `python -m extract.reference` can build a
stand-in IR from a hand-written reference (every quote in it says so); the
ADXL345 driver was developed that way and then regenerated from the real
extraction, which left the program ROM and bitstream unchanged.

The checked-in `generated/` files are tested to match a fresh generation, so
they can't drift from the IR.

## Hardware bring-up: BME280 on the iCEBreaker

The board design reads the BME280 over I2C and prints every register access over
the iCEBreaker's USB serial port; `host/monitor.py` turns that into readings.

```
program ROM -> reg_sequencer -> i2c_reg_master -> BME280
                     |
                  uart_tx -> USB serial -> host/monitor.py -> 25.08 C  1006.53 hPa  34.2 %RH
```

| Part | File |
| --- | --- |
| Board top (pins, reset, LEDs, open-drain I/O) | `rtl/boards/icebreaker/top_icebreaker.sv` |
| Board-independent system | `rtl/core/sensor_system.sv` |
| Sequencer that runs register programs | `rtl/core/reg_sequencer.sv` |
| BME280 program (later generated from the IR) | `rtl/programs/bme280_program.sv` |
| Pin constraints | `constraints/icebreaker.pcf` |
| Serial monitor and compensation math | `host/monitor.py`, `host/bme280_decode.py` |

### Wiring (PMOD1A, top row)

| BME280 breakout | iCEBreaker PMOD1A |
| --- | --- |
| VIN / VCC | 3V3 (pin 6) |
| GND | GND (pin 5) |
| SCL | P1A1 (pin 1) |
| SDA | P1A2 (pin 2) |
| SDO | GND for address 0x76 (tie to 3V3 for 0x77, and change `DEV_ADDR` in the top) |
| CSB | 3V3 (selects I2C; most breakouts already pull it up) |

I2C needs 4.7k-10k pull-ups on SCL and SDA. Most BME280 breakouts have them; the
FPGA's internal pull-ups are switched on too but are too weak on their own.
Check the pin numbers against the official iCEBreaker PCF before power-up.

### Build the bitstream

```powershell
.\.venv\Scripts\python.exe scripts\build_icebreaker.py
```

Writes `build/icebreaker/top_icebreaker.bin` and checks the PDR targets.
Current result: 400 / 5280 logic cells (7.6%), 50.8 MHz Fmax (runs at 12 MHz).

### Flash and run

Flashing needs a programmer tool, either `iceprog` (OSS CAD Suite) or
`openFPGALoader`. On Windows the FTDI chip's **interface 0** needs the WinUSB
driver (Zadig); leave **interface 1** alone, since that is the serial port.

```powershell
iceprog build\icebreaker\top_icebreaker.bin
.\.venv\Scripts\python.exe host\monitor.py COM5
```

What to expect: `chip_id 0x60: BME280 found`, then a reading every second.
LEDG blinks with I2C activity. LEDR on means a NACK: check wiring, pull-ups and
the address. A chip ID of 0x58 means the board is a BMP280 (no humidity).

## Setup (Windows)

Needs Python 3.9+ and Icarus Verilog 12 on PATH.

```powershell
py -3.11 -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
```

## Run the tests

```powershell
.\.venv\Scripts\python.exe -m pytest sim host extract gen -v
```

`sim/test_system.py` runs the whole board design (minus pins) against the BME280
model and decodes the UART output with the host code; the result is checked
against Bosch's worked example (25.08 C, 100653 Pa).

Waveforms are written to `build/sim_i2c/tb_i2c.fst` and
`build/sim_spi_mode<N>/tb_spi.fst` (open with GTKWave or Surfer).

SPI ports: `sclk`, `mosi`, `miso`, `cs_n`. `err` is always 0 on SPI (no
acknowledge), so both masters share the same register-access port.

## Register-access port

| Signal | Dir | Meaning |
| --- | --- | --- |
| `req` | in | Pulse for one cycle to start an access |
| `we` | in | 1 = write, 0 = read |
| `addr[7:0]` | in | Register address inside the chip |
| `wdata[7:0]` | in | Data to write |
| `rdata[7:0]` | out | Data read (valid with `ack`) |
| `ack` | out | One-cycle pulse when the access finishes |
| `err` | out | Valid with `ack`: the chip did not acknowledge |
| `busy` | out | High while an access is running |
