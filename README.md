![Datasheet-to-driver: sensor datasheet PDF in, tested FPGA driver out](docs/img/banner.jpg)

[![CI](https://github.com/rohtakpat314/datasheet-to-driver/actions/workflows/ci.yml/badge.svg?branch=main&event=push)](https://github.com/rohtakpat314/datasheet-to-driver/actions/workflows/ci.yml)

**Sensor datasheet in. Verified FPGA register driver out.**

`d2d` turns a vendor PDF into synthesizable SystemVerilog in about two minutes:

1. **Extract.** Claude reads the datasheet into a typed register map. Every value carries a verbatim quote, checked against the PDF text.
2. **Generate.** The map and a short spec compile to a SystemVerilog sequencer ROM and a C header.
3. **Verify.** cocotb simulates the driver against a chip model built from the extracted map.
4. **Build.** Yosys/nextpnr bitstream for iCE40 (iCEBreaker), or a Quartus project for Cyclone V (DE1-SoC).

![d2d build: every step passes in 14 seconds](docs/img/build.png)

## Results

Five chips, five vendors: Bosch BME280, Analog Devices ADXL345, ST LIS3DH,
Microchip MCP23017, Texas Instruments TMP117.

| Metric | Result |
| --- | --- |
| Register facts correct (vs. hand-checked references) | **563 / 563** |
| Quotes found verbatim in the source PDF | **383 / 383** |
| API cost per datasheet | **≈ $0.65** |

Method and per-chip detail: [BENCHMARK.md](BENCHMARK.md).

## Quick start

Requires Python 3.10+ and [Icarus Verilog](https://bleyer.org/icarus/).

```bash
git clone https://github.com/rohtakpat314/datasheet-to-driver
cd datasheet-to-driver
python -m venv .venv
.venv\Scripts\pip install -e .

.\d2d doctor          # verify the toolchain
.\d2d build bme280    # generate, simulate and build an included driver
.\d2d report          # open the register report
```

On macOS/Linux, use `.venv/bin/pip` and `.venv/bin/d2d`. The included chips
are pre-extracted, so no API key is needed.

The report is a single offline page. For each register it shows the bit
layout, fields, the value the driver writes, and the datasheet quote behind
each value, with a link to the source page. Anything that needs review is
queued under **To check**. Keys: `/` search, `j`/`k` move, `n` next to check.

![d2d report: BME280 ctrl_meas with its bits, driver value and datasheet quote](docs/img/report.png)

## Your own sensor

```bash
ant auth login                       # or set ANTHROPIC_API_KEY
.\d2d build datasheets/mychip.pdf    # extract, generate, verify, build
.\d2d report mychip                  # review what was extracted
```

The default driver reads the chip ID and data registers. Configure it in
`drivers/mychip.json`, then rerun `.\d2d build mychip` (no API call):

```json
{"write": "CTRL_REG1", "fields": {"ODR": 5}}
```

## Guarantees

- **Traceable.** Any value whose quote is not found in the PDF is flagged.
- **Spec-checked.** Unknown registers, read-only writes and out-of-range field values fail the build with a one-line error.
- **Datasheet errata surfaced.** Extraction flagged real errors in the Bosch and Analog Devices datasheets.
- **Deterministic.** Identical inputs produce byte-identical RTL. The generated BME280 bitstream matches the hand-written reference.

## Status

**Verified in simulation and CI, for all five chips:** exact bus traffic per
spec, writes confined to writable bits, datasheet bus-speed limits, and
plausible decoded readings. Every design closes timing above 50 MHz in under
10% of the device.

**Not yet verified on silicon.** The chip models derive from the datasheet, so
electrical effects it omits (pull-up strength, edge rates, undocumented quirks)
appear only on hardware. Bring-up guide for iCEBreaker and DE1-SoC:
[docs/hardware.md](docs/hardware.md).

| Supported | Not yet supported |
| --- | --- |
| I2C and SPI (modes 0–3) | Registers wider than 16 bits |
| 8- and 16-bit registers, either byte order | Status-bit or interrupt polling |
| Burst reads up to 255 registers | FIFO streaming |
| Fixed delays; up to 256 steps per driver | Multi-byte SPI commands |

Unsupported specs are rejected at build time, never built incorrectly.

## Development

```bash
pytest d2d extract gen host sim    # 109 tests, no API key needed
```

| Path | Contents |
| --- | --- |
| `extract/` | Datasheet extraction and quote verification |
| `gen/` | Driver generator: IR to SystemVerilog and C |
| `rtl/` | I2C, SPI and UART masters; register sequencer; board tops |
| `sim/` | cocotb testbenches and chip models |
| `d2d/` | CLI and report |
