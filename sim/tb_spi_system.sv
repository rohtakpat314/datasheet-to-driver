// Test top: a generated <chip>_system (SPI) with a cocotb chip model on the bus.
// The wrapper is chosen with +define+SENSOR_SYSTEM=<chip>_system. Its SPI_HZ
// default (from the datasheet) is kept; UART and wait unit are sped up.

`timescale 1ns/1ps
`default_nettype none

`ifndef SENSOR_SYSTEM
`define SENSOR_SYSTEM adxl345_system
`endif

module tb_spi_system (
    input  wire clk,          // 12 MHz, as on the iCEBreaker
    input  wire rst,
    output wire sclk,
    output wire mosi,
    input  wire miso,
    output wire cs_n,
    output wire uart_tx,
    output wire activity,
    output wire err_seen
);

    `SENSOR_SYSTEM #(
        .CLK_HZ   (12_000_000),
        .BAUD     (1_000_000),   // 12 clocks per bit
        .WAIT_UNIT(100)
    ) dut (
        .clk     (clk),
        .rst     (rst),
        .sclk    (sclk),
        .mosi    (mosi),
        .miso    (miso),
        .cs_n    (cs_n),
        .uart_tx (uart_tx),
        .activity(activity),
        .err_seen(err_seen)
    );

endmodule

`default_nettype wire
