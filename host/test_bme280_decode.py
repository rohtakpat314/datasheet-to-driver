"""Checks the compensation math against Bosch's published worked example.

The BMP280 datasheet's example (section 3.12) uses the same temperature and
pressure formulas as the BME280: with these calibration values and raw
readings it gives 25.08 C and about 100653.27 Pa.
"""

import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent))
from bme280_decode import Calibration, Decoder, compensate_p, compensate_t  # noqa: E402

EXAMPLE = Calibration(
    T1=27504, T2=26435, T3=-1000,
    P1=36477, P2=-10685, P3=3024, P4=2855, P5=140, P6=-7, P7=15500, P8=-14600, P9=6000,
    H1=0, H2=0, H3=0, H4=0, H5=0, H6=0,
)


def test_temperature_reference():
    t, t_fine = compensate_t(519888, EXAMPLE)
    assert t_fine == 128422
    assert t == pytest.approx(25.08)


def test_pressure_reference():
    # 100653.27 Pa is the 64-bit integer formula's result (25767236 / 256); the
    # double formula used here lands about 0.01 Pa lower.
    _, t_fine = compensate_t(519888, EXAMPLE)
    assert compensate_p(415148, t_fine, EXAMPLE) == pytest.approx(100653.27, abs=0.05)


def test_decoder_parses_lines():
    dec = Decoder()
    assert dec.feed("F4<27") is None
    assert dec.feed("D0=60") is None
    assert dec.chip_id == 0x60
    assert dec.feed("88!") is None
    assert dec.nacks == [0x88]
    assert dec.feed("garbage") is None
