![Datasheet-to-driver: sensor datasheet PDF in, tested FPGA driver out](docs/img/banner.jpg)

[![CI](https://github.com/rohtakpat314/datasheet-to-driver/actions/workflows/ci.yml/badge.svg?branch=main&event=push)](https://github.com/rohtakpat314/datasheet-to-driver/actions/workflows/ci.yml)

**Give it a sensor's datasheet. Get a working FPGA driver.**

Hooking a sensor up to an FPGA usually means hours of reading register tables
and hand-writing Verilog. This tool does it in about two minutes:

1. **Claude reads the datasheet** and pulls out every register, with a quote from the PDF as proof.
2. **The tool writes the driver** in SystemVerilog, plus a C header.
3. **It tests the driver** in simulation against a model of the chip.
4. **It builds a bitstream** for the iCEBreaker FPGA board.

![d2d build: every step passes in 14 seconds](docs/img/build.png)

## Does it work?

Tested on 5 sensors from 5 different companies:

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

The report shows every register next to the datasheet quote it came from, and
each page number opens the PDF at that page:

![d2d report: ADXL345 register map with verified datasheet quotes](docs/img/report.png)

## Use your own sensor

1. Save its datasheet to `datasheets/mychip.pdf`.
2. Sign in to the Claude API: run `ant auth login`, or set `ANTHROPIC_API_KEY` yourself.
3. Run `.\d2d build datasheets/mychip.pdf`.

You get a driver that reads the chip's ID and data registers.
To change settings like sample rate, edit `drivers/mychip.json`:

```json
{"write": "CTRL_REG1", "fields": {"ODR": 5}}
```

Then run `.\d2d build mychip` again. This rebuild doesn't call the API.

## Good to know

- **Every value is checked.** If a quote can't be found in the PDF, the value is flagged.
- **Mistakes in the spec are caught.** A misspelled register or a value too big for its field is an error, not a broken driver.
- **It catches datasheet typos.** Claude flagged errors in the Bosch and Analog Devices datasheets.
- **Works with 8- and 16-bit registers**, with either byte order, and up to 256 steps per driver. A broken spec gets a one-line error saying which field is wrong.
- **Not tried on a real board yet.** Wiring is in [docs/hardware.md](docs/hardware.md).

## For developers

```bash
pytest extract gen host sim    # 99 tests, no API key needed
```

| Folder | What's in it |
| --- | --- |
| `extract/` | Reads datasheets with Claude |
| `gen/` | Writes the driver code |
| `rtl/` | Hand-written Verilog building blocks |
| `sim/` | Simulation tests |
| `d2d/` | The `d2d` command |
