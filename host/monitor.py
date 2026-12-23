"""Read BME280 data from the iCEBreaker over USB serial and print readings.

    python host/monitor.py COM5           # Windows
    python host/monitor.py --raw COM5     # also print every register line
"""

from __future__ import annotations

import argparse
import sys
from pathlib import Path

import serial  # pyserial

sys.path.insert(0, str(Path(__file__).resolve().parent))
from bme280_decode import Decoder  # noqa: E402


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("port", help="serial port, e.g. COM5")
    ap.add_argument("--baud", type=int, default=115_200)
    ap.add_argument("--raw", action="store_true", help="print raw register lines")
    args = ap.parse_args()

    dec = Decoder()
    print(f"Listening on {args.port} at {args.baud} baud. Press the iCEBreaker button to restart. Ctrl+C to quit.")
    with serial.Serial(args.port, args.baud, timeout=2) as port:
        while True:
            line = port.readline().decode("ascii", errors="replace").strip()
            if not line:
                continue
            if args.raw:
                print(f"  {line}")
            if line.endswith("!"):
                print(f"NACK at register 0x{line[:2]}: check wiring, pull-ups and I2C address (0x76/0x77)")
            reading = dec.feed(line)
            if line.upper() == "D0=60":
                print("chip_id 0x60: BME280 found")
            elif line.upper().startswith("D0="):
                print(f"chip_id 0x{line[3:5]}: not a BME280 (0x58 = BMP280)")
            if reading:
                print(f"{reading.temperature_c:6.2f} C   {reading.pressure_pa / 100:8.2f} hPa   {reading.humidity_pct:5.1f} %RH")


if __name__ == "__main__":
    try:
        sys.exit(main())
    except KeyboardInterrupt:
        pass
