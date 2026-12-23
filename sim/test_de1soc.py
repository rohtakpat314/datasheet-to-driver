"""The DE1-SoC board top in simulation: real tristate I2C pins with pull-ups,
the reset button, the LEDs and the UART pin, driving a BME280 model."""

from __future__ import annotations

import cocotb
from cocotb.clock import Clock
from cocotb.triggers import ClockCycles, Timer

from bme280_model import BME280Model
from uart_rx import UartRx

CLK_PERIOD_NS = 20                      # 50 MHz
BAUD = 1e9 / (12 * CLK_PERIOD_NS)       # tb_de1soc: 12 clocks per UART bit


async def setup(dut, model_address: int):
    Clock(dut.clk, CLK_PERIOD_NS, unit="ns").start()
    dut.key0.value = 0                  # button held: reset
    model = BME280Model(dut.scl, dut.sda, dut.s_scl_oe, dut.s_sda_oe, address=model_address)
    rx = UartRx(dut.uart_tx, BAUD)
    await ClockCycles(dut.clk, 20)
    dut.key0.value = 1                  # released: power-on reset counts down
    model.start()
    rx.start()
    return model, rx


async def wait_lines(rx: UartRx, n: int, timeout_ms: float) -> None:
    waited = 0.0
    while len(rx.lines) < n:
        await Timer(50, unit="us")
        waited += 0.05
        assert waited < timeout_ms, f"timed out; got {rx.lines[-5:]}"


@cocotb.test()
async def test_bme280_through_board_pins(dut):
    """Bring-up writes and the chip ID arrive on the UART pin; the activity LED toggles."""
    model, rx = await setup(dut, model_address=0x76)
    assert int(dut.scl.value) == 1 and int(dut.sda.value) == 1, "pull-ups should hold an idle bus high"
    leds = set()
    for _ in range(40):
        await wait_lines(rx, len(rx.lines) + 1, timeout_ms=5)
        leds.add(int(dut.ledr.value) & 1)
        if len(rx.lines) >= 6:
            break
    assert rx.framing_errors == 0
    assert rx.lines[:3] == ["F2<01", "F4<27", "D0=60"], rx.lines[:3]
    assert model.regs[0xF4] == 0x27
    assert leds == {0, 1}, "LEDR[0] should toggle with bus activity"
    assert (int(dut.ledr.value) >> 1) & 1 == 0, "LEDR[1] must stay off when the sensor answers"


@cocotb.test()
async def test_wrong_address_lights_error_led(dut):
    """With the sensor at 0x77, accesses are NACKed: '!' lines and LEDR[1] on."""
    _, rx = await setup(dut, model_address=0x77)
    await wait_lines(rx, 2, timeout_ms=5)
    assert rx.lines[0].endswith("!"), rx.lines[:2]
    assert (int(dut.ledr.value) >> 1) & 1 == 1
