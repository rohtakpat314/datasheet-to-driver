from tmp117_decode import Decoder, to_celsius


def test_datasheet_examples():
    # 7.8125 m°C per LSB, two's complement: 0x0C80 = 25 C, 0xFF80 = -1 C, 0x6400 = 200 C
    assert to_celsius(0x0C80) == 25.0
    assert to_celsius(0xFF80) == -1.0
    assert to_celsius(0x6400) == 200.0
    assert to_celsius(0x0001) == 0.0078125


def test_decoder_reads_id_and_skips_reset_value():
    dec = Decoder()
    assert dec.feed("0F=0117") is None and dec.device_id == 0x0117
    assert dec.feed("00=8000") is None          # power-on value before the first conversion
    assert dec.feed("01<0220") is None          # a write
    assert dec.feed("2A=FF") is None            # an 8-bit line
    assert dec.feed("00=0C80") == 25.0
