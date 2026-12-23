// Test top: full sensor_system with a cocotb BME280 on the I2C bus.
// Faster I2C, UART and wait unit than hardware to keep simulation short.

`timescale 1ns/1ps
`default_nettype none

module tb_system #(
    parameter logic [6:0] DEV_ADDR = 7'h76
) (
    input  wire clk,          // 12 MHz, as on the iCEBreaker
    input  wire rst,
    input  wire s_scl_oe,
    input  wire s_sda_oe,
    output wire scl,
    output wire sda,
    output wire uart_tx,
    output wire activity,
    output wire err_seen
);

    wire m_scl_oe, m_sda_oe;
    assign scl = !(m_scl_oe || s_scl_oe);
    assign sda = !(m_sda_oe || s_sda_oe);

    sensor_system #(
        .CLK_HZ   (12_000_000),
        .I2C_HZ   (375_000),     // 8 clocks per quarter period
        .BAUD     (1_000_000),   // 12 clocks per bit
        .WAIT_UNIT(100),
        .DEV_ADDR (DEV_ADDR)
    ) dut (
        .clk     (clk),
        .rst     (rst),
        .scl_i   (scl),
        .sda_i   (sda),
        .scl_oe  (m_scl_oe),
        .sda_oe  (m_sda_oe),
        .uart_tx (uart_tx),
        .activity(activity),
        .err_seen(err_seen)
    );

endmodule

`default_nettype wire
