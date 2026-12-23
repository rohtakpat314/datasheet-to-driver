// Test top: the DE1-SoC board top with a cocotb sensor on GPIO_0, pull-ups on
// the I2C lines as on a breakout board. Faster bus and UART than hardware.

`timescale 1ns/1ps
`default_nettype none

module tb_de1soc #(
    parameter logic [6:0] DEV_ADDR = 7'h76
) (
    input  wire       clk,          // 50 MHz
    input  wire       key0,
    input  wire       s_scl_oe,
    input  wire       s_sda_oe,
    output wire       scl,
    output wire       sda,
    output wire       uart_tx,
    output wire [1:0] ledr
);

    wire [2:0] gpio;
    pullup (gpio[0]);
    pullup (gpio[1]);
    assign gpio[0] = s_scl_oe ? 1'b0 : 1'bz;
    assign gpio[1] = s_sda_oe ? 1'b0 : 1'bz;
    assign scl = gpio[0];
    assign sda = gpio[1];
    assign uart_tx = gpio[2];

    top_de1soc #(
        .CLK_HZ   (50_000_000),
        .I2C_HZ   (1_562_500),   // 8 clocks per quarter period
        .BAUD     (4_166_667),   // 12 clocks per bit
        .WAIT_UNIT(100)
    ) dut (
        .CLOCK_50(clk),
        .KEY     (key0),
        .LEDR    (ledr),
        .GPIO_0  (gpio)
    );

endmodule

`default_nettype wire
