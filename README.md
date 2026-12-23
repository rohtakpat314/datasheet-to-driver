![Datasheet-to-driver: sensor datasheet PDF in, tested FPGA driver out](docs/img/banner.jpg)

[![CI](https://github.com/rohtakpat314/datasheet-to-driver/actions/workflows/ci.yml/badge.svg?branch=main&event=push)](https://github.com/rohtakpat314/datasheet-to-driver/actions/workflows/ci.yml)

**Give it a sensor's datasheet. Get a tested FPGA driver.**

`d2d` does four things, in about two minutes:

1. **Reads the datasheet.** Claude finds every register. Each value comes with a quote from the PDF, and the quote is checked.
2. **Writes the driver** in SystemVerilog, plus a C header.
3. **Tests the driver** in simulation, against a model of the chip.
4. **Builds it** for the iCEBreaker or the DE1-SoC FPGA board.

![d2d build: every step passes in 14 seconds](docs/img/build.png)

## Does it work?

Tested on 5 chips from 5 companies: Bosch BME280, Analog Devices ADXL345,
ST LIS3DH, Microchip MCP23017 and Texas Instruments TMP117.

| | Result |
| --- | --- |
| Register details correct | **563 of 563** |
| Quotes found word for word in the PDF | **383 of 383** |
| Cost per datasheet | **about $0.65** |

Details: [BENCHMARK.md](BENCHMARK.md)

## Try it

You need Python 3.10+ and [Icarus Verilog](https://bleyer.org/icarus/).

```bash
git clone https://github.com/rohtakpat314/datasheet-to-driver
cd datasheet-to-driver
python -m venv .venv
.venv\Scripts\pip install -e .

.\d2d doctor          # check your setup
.\d2d build bme280    # build a driver for an included chip
.\d2d report          # see what was found in the datasheet
```

On Mac or Linux, use `.venv/bin/pip` and `.venv/bin/d2d`. You don't need an
API key for the included chips.

The report is one web page that works offline. Click a register to see its
bits, the value the driver writes, and the datasheet quote behind it.
**To check** lists anything worth a second look. Keys: `/` search, `j`/`k`
move, `n` next to check.

![d2d report: BME280 ctrl_meas with its bits, driver value and datasheet quote](docs/img/report.png)

## Use your own sensor

```bash
ant auth login                       # or set ANTHROPIC_API_KEY
.\d2d build datasheets/mychip.pdf    # read, write, test and build
.\d2d report mychip                  # check what was found
```

The driver reads the chip's ID and data. To change a setting, edit
`drivers/mychip.json`, then run `.\d2d build mychip` again. This doesn't use
the API.

```json
{"write": "CTRL_REG1", "fields": {"ODR": 5}}
```

## Why you can trust it

- **Every value has proof.** If a quote isn't in the PDF, the value is flagged.
- **Mistakes stop the build.** A wrong register name or a value that's too big gives a one-line error.
- **It finds datasheet errors.** It caught real mistakes in the Bosch and Analog Devices datasheets.
- **Same input, same output.** Every run makes exactly the same code.

## What's tested, and what isn't

**Tested in simulation, for all 5 chips:** the driver sends the right data,
only writes bits it's allowed to, and stays within the chip's speed limit. Every
design runs faster than 50 MHz and uses under 10% of the FPGA.

**Not tested on a real board yet.** Some problems only show up on real
hardware. To try it on a board, see [docs/hardware.md](docs/hardware.md).

| Works | Doesn't work yet |
| --- | --- |
| I2C and SPI | Registers bigger than 16 bits |
| 8-bit and 16-bit registers | Waiting for a status bit or interrupt |
| Reading up to 255 registers at once | FIFO streaming |
| Delays, up to 256 steps | SPI commands longer than 1 byte |

If a chip needs something that doesn't work yet, you get an error, not a
broken driver.

## For developers

```bash
pytest d2d extract gen host sim    # 109 tests, no API key needed
```

| Folder | What's in it |
| --- | --- |
| `extract/` | Reads datasheets |
| `gen/` | Writes the driver code |
| `rtl/` | I2C, SPI and UART blocks, and the board files |
| `sim/` | Simulation tests and chip models |
| `d2d/` | The `d2d` command and report |
