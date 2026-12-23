"""Decode TMP117 readings from the sequencer's UART lines.

The generated driver reads 16-bit registers and prints them as AA=VVVV:
    0F=0117   Device_ID
    00=0C80   Temp_Result: signed, 1 LSB = 7.8125 m°C  ->  25.0000 °C
"""

from __future__ import annotations

TEMP_RESULT = 0x00
DEVICE_ID = 0x0F
LSB_C = 0.0078125


def to_celsius(raw: int) -> float:
    """Signed 16-bit Temp_Result to degrees Celsius."""
    if raw & 0x8000:
        raw -= 0x10000
    return raw * LSB_C


class Decoder:
    def __init__(self) -> None:
        self.device_id: int | None = None

    def feed(self, line: str) -> float | None:
        """Returns a temperature for each Temp_Result line, else None."""
        line = line.strip()
        if len(line) != 7 or line[2] != "=":
            return None                    # 8-bit lines, writes, NACKs
        addr, value = int(line[:2], 16), int(line[3:], 16)
        if addr == DEVICE_ID:
            self.device_id = value
        elif addr == TEMP_RESULT and value != 0x8000:   # 0x8000: no conversion yet
            return to_celsius(value)
        return None
