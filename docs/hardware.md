# Running on an iCEBreaker

Not yet tried on a real board. Everything below is checked in simulation
only, so follow the bring-up checklist the first time. Check the pin numbers
against the official iCEBreaker PCF before powering up.

## Wiring (PMOD1A)

**I2C sensors:** P1A1 = SCL, P1A2 = SDA, plus 3V3 and GND.
SCL and SDA need 4.7–10 kΩ pull-ups (most breakout boards have them).

**SPI sensors:** P1A1 = CS, P1A2 = MOSI, P1A3 = MISO, P1A4 = SCLK, plus 3V3 and GND.

## Flash and watch the readings

```powershell
iceprog build\icebreaker_bme280_generated\top_icebreaker.bin
.\.venv\Scripts\python.exe host\monitor.py COM5
```

You should see readings such as `25.08 C  1006.53 hPa  34.2 %RH`.

- **Green LED blinking:** the bus is active.
- **Red LED on:** the sensor didn't answer. Check the wiring, pull-ups and I2C address.

## Bring-up checklist

Do these in order; each step rules out one kind of problem.

1. **Power and pins.** Board off: check 3V3 and GND reach the sensor, and that
   the pins match the wiring above. I2C: measure about 3.3 V on SCL and SDA
   with the board powered and idle (this proves the pull-ups are there).
2. **Bitstream loads.** Flash it. The LEDs should change within a second.
3. **Serial port.** Run `host\monitor.py`. Lines should arrive at 115200 baud
   (one line per register read, such as `D0=60`).
4. **Chip answers.** The first line is the ID register. Compare it with the
   value in the datasheet (BME280 `D0=60`, ADXL345 `00=E5`, LIS3DH `0F=33`,
   TMP117 `0F=0117`). A line ending in `!` means no acknowledge: check the I2C
   address in `drivers/<chip>.json` and the SDO/ADDR pin on the breakout.
5. **Readings make sense.** Room temperature about 20–25 °C; an accelerometer
   lying flat shows about 1 g on Z. Tilt or warm it and watch the numbers move.
6. **Report back.** Note what worked in an issue, so the README's
   "not proven yet" line can change.

If steps 1–3 pass but step 4 fails on every address, slow the bus: set
`I2C_HZ` lower in `rtl/boards/icebreaker/top_icebreaker.sv` and rebuild.

On Windows, flashing needs the WinUSB driver (installed with Zadig) on the
board's interface 0 only. Leave interface 1 alone: it's the serial port.

# Running on a Terasic DE1-SoC (Cyclone V)

Simulated (`sim/test_de1soc.py`) and synthesized for Cyclone V with Yosys, but
not yet compiled with Quartus or run on a board. I2C drivers only for now
(BME280, TMP117, LIS3DH, MCP23017).

## What you need

- The DE1-SoC and its USB cable (for programming)
- An I2C sensor breakout, 3.3 V
- A **3.3 V USB-serial adapter** (FTDI or CP2102, about $5-10). The board's own
  USB-UART port is wired to the ARM processor, not the FPGA.
- Quartus Prime Lite (free, from Intel) with **Cyclone V** device support

## Check the pins once

Before the first build, compare the pin numbers in `constraints/de1soc.qsf`
with the DE1-SoC User Manual (CLOCK_50, KEY[0], LEDR[0..1], GPIO_0[0..2]), or
replace those lines with the ones from the board's official `DE1_SoC.qsf`. The
port names match Terasic's, so the official lines work as they are.

## Wiring (GPIO_0 header, JP1)

| JP1 pin | Signal | Connect to |
|---|---|---|
| 1 | GPIO_0[0] | sensor SCL |
| 2 | GPIO_0[1] | sensor SDA |
| 3 | GPIO_0[2] | adapter **RX** |
| 29 | 3.3 V | sensor VIN / 3V3 |
| 12 or 30 | GND | sensor GND and adapter GND |

Pin 11 is 5 V: don't use it for the sensor. Leave the adapter's own 5 V/3.3 V
output pin unconnected.

## Build, program, watch

```powershell
.\.venv\Scripts\python.exe scripts\build_de1soc.py --program
```

Add `--generated tmp117` (or another I2C chip) to use a generated driver. If
`quartus_sh` isn't found, the script writes `build\de1soc\top_de1soc.qpf`: open
it in Quartus, click Compile, then program `output_files\top_de1soc.sof` with
the Programmer (the FPGA is the second device in the JTAG chain).

Then read the adapter's COM port:

```powershell
.\.venv\Scripts\python.exe host\monitor.py COM7
```

- **LEDR0 blinking:** the bus is active.
- **LEDR1 on:** the sensor didn't answer. Check wiring, pull-ups and the I2C
  address in `drivers\<chip>.json` (many BME280 boards use 0x77).
- **KEY0:** reset.
