from adxl345_decode import Decoder, to_g


def test_to_g_signs():
    assert to_g(0x00, 0x01) == 1.0            # +256 LSB
    assert to_g(0xFE, 0xFF) == -2 / 256       # two's complement
    assert to_g(0x00, 0x80) == -128.0


def test_decoder_needs_all_six_bytes():
    dec = Decoder()
    lines = ["00=E5", "2D<08", "32=04", "33=00", "34=FE", "35=FF", "36=00"]
    assert [dec.feed(l) for l in lines] == [None] * len(lines)
    s = dec.feed("37=01")
    assert dec.devid == 0xE5
    assert (s.x_g, s.y_g, s.z_g) == (4 / 256, -2 / 256, 1.0)
