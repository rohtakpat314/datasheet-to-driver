# Running on an iCEBreaker

Not yet tried on a real board. Check the pin numbers against the official
iCEBreaker PCF before powering up.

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

On Windows, flashing needs the WinUSB driver (installed with Zadig) on the
board's interface 0 only. Leave interface 1 alone: it's the serial port.
