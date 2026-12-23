![Datasheet-to-driver: sensor datasheet PDF in, tested FPGA driver out](docs/img/banner.jpg)

[![CI](https://github.com/rohtakpat314/datasheet-to-driver/actions/workflows/ci.yml/badge.svg?branch=main&event=push)](https://github.com/rohtakpat314/datasheet-to-driver/actions/workflows/ci.yml)

**Give it a sensor's datasheet. Get a working FPGA driver.**

Hooking a sensor up to an FPGA usually means hours of reading register tables
and hand-writing SystemVerilog. This tool does it in about two minutes:

1. **Claude reads the datasheet** and pulls out every register, with a quote from the PDF as proof.
2. **The tool writes the driver** in SystemVerilog, plus a C header.
3. **It tests the driver** in simulation against a model of the chip.
4. **It builds a bitstream** for the iCEBreaker FPGA board, or a Quartus project for the DE1-SoC (Cyclone V).

![d2d build: every step passes in 14 seconds](docs/img/build.png)

## Does it work?

Tested on 5 chips from 5 different companies: Bosch (BME280), Analog Devices (ADXL345),
ST (LIS3DH), Microchip (MCP23017) and Texas Instruments (TMP117).

- **563 of 563** register details correct
- **383 of 383** quotes found word for word in the PDFs
- **About $0.65** per datasheet

Full results: [BENCHMARK.md](BENCHMARK.md)

## Try it

You need Python 3.10+ and [Icarus Verilog](https://bleyer.org/icarus/).

```bash
git clone https://github.com/rohtakpat314/datasheet-to-driver
cd datasheet-to-driver
python -m venv .venv
.venv\Scripts\pip install -e .
```

macOS/Linux: use `.venv/bin/pip` here, and `.venv/bin/d2d` wherever this README says `.\d2d`.

Then run:

```bash
.\d2d doctor          # checks your setup
.\d2d build bme280    # builds a driver for an included sensor
.\d2d report          # opens a web page showing what was extracted
```

No API key needed for these; the included sensors are already extracted.

The report is one offline page. Pick a register to see its bits, its fields,
the value the driver writes, and the exact datasheet quote behind each one.
**Open PDF** jumps to that page. **To check** steps through everything worth a
second look. Keys: `/` search, `j`/`k` move, `n` next to check.

![d2d report: BME280 ctrl_meas with its bits, driver value and datasheet quote](docs/img/report.png)

## Use your own sensor

1. Save its datasheet to `datasheets/mychip.pdf`.
2. Sign in to the Claude API: run `ant auth login`, or set `ANTHROPIC_API_KEY` yourself.
3. Run `.\d2d build datasheets/mychip.pdf`.

You get a driver that reads the chip's ID and data registers. To check what
Claude extracted, run `.\d2d report mychip`. That works even if the chip is
one the driver step doesn't support yet.
To change settings like sample rate, edit `drivers/mychip.json`:

```json
{"write": "CTRL_REG1", "fields": {"ODR": 5}}
```

Then run `.\d2d build mychip` again. This rebuild doesn't call the API.

## Good to know

- **Every value is checked.** If a quote can't be found in the PDF, the value is flagged.
- **Mistakes in the spec are caught.** A misspelled register or a value too big for its field is an error, not a broken driver.
- **It catches datasheet typos.** Claude flagged errors in the Bosch and Analog Devices datasheets.
- **A broken spec gets a one-line error** saying which file and field is wrong.

## What's proven, and what isn't

**Proven in simulation and CI, for all 5 chips:** the driver sends exactly the
bus traffic its spec asks for, writes only bits the datasheet says are writable,
stays within the datasheet's bus speed, and decodes sensible readings. Every
bitstream fits in under 10% of the FPGA and meets timing at 50 MHz or faster
(it runs at 12 MHz).

**Not proven yet: real hardware.** The chip models come from the datasheet, so
anything the datasheet leaves out (pull-up strength, slow edges, chip quirks)
is only found on a real board. [docs/hardware.md](docs/hardware.md) has the
wiring and a step-by-step bring-up checklist for the iCEBreaker and the DE1-SoC.

**Supported:** 8- and 16-bit registers in either byte order, burst reads of up
to 255 neighbouring registers per step, fixed delays, and up to 256 steps per
driver.

**Not supported yet:** registers wider than 16 bits, waiting on a status bit or
an interrupt pin, FIFO streaming, and SPI chips that need more than one command
byte. A spec that needs one of these is rejected with an error, not built wrong.

## For developers

```bash
pytest d2d extract gen host sim    # 109 tests, no API key needed
```

| Folder | What's in it |
| --- | --- |
| `extract/` | Reads datasheets with Claude |
| `gen/` | Writes the driver code |
| `rtl/` | Hand-written SystemVerilog building blocks: I2C, SPI, UART, sequencer |
| `sim/` | Simulation tests |
| `d2d/` | The `d2d` command |
