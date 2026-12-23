// Test top: i2c_reg_master on an open-drain bus with a cocotb-driven target.
// The target model drives s_scl_oe / s_sda_oe; 1 pulls the line low.

`timescale 1ns/1ps
`default_nettype none

module tb_i2c #(
    parameter logic [6:0] DEV_ADDR = 7'h76
) (
    input  wire        clk,
    input  wire        rst,
    input  wire        req,
    input  wire        we,
    input  wire        wide,
    input  wire  [7:0] addr,
    input  wire  [15:0] wdata,
    output wire  [15:0] rdata,
    output wire        ack,
    output wire        err,
    output wire        busy,
    input  wire        s_scl_oe,
    input  wire        s_sda_oe,
    output wire        scl,
    output wire        sda
);

    wire m_scl_oe, m_sda_oe;

    // Wired-AND bus with pull-ups.
    assign scl = !(m_scl_oe || s_scl_oe);
    assign sda = !(m_sda_oe || s_sda_oe);

    // 4 MHz clock, 100 kHz SCL: 10 clocks per quarter period.
    i2c_reg_master #(
        .CLK_HZ  (4_000_000),
        .I2C_HZ  (100_000),
        .DEV_ADDR(DEV_ADDR)
    ) dut (
        .clk   (clk),
        .rst   (rst),
        .req   (req),
        .we    (we),
        .wide  (wide),
        .addr  (addr),
        .wdata (wdata),
        .rdata (rdata),
        .ack   (ack),
        .err   (err),
        .busy  (busy),
        .scl_i (scl),
        .sda_i (sda),
        .scl_oe(m_scl_oe),
        .sda_oe(m_sda_oe)
    );

endmodule

`default_nettype wire
