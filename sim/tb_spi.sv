// Test top: spi_reg_master with a cocotb-driven target on MISO.

`timescale 1ns/1ps
`default_nettype none

module tb_spi #(
    parameter bit CPOL = 1'b1,
    parameter bit CPHA = 1'b1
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
    output wire        sclk,
    output wire        mosi,
    input  wire        miso,
    output wire        cs_n
);

    // 10 MHz clock, 1 MHz SCLK: 5 clocks per half period.
    spi_reg_master #(
        .CLK_HZ    (10_000_000),
        .SPI_HZ    (1_000_000),
        .CPOL      (CPOL),
        .CPHA      (CPHA),
        .READ_FLAG (8'h80),
        .WRITE_FLAG(8'h00),
        .ADDR_MASK (8'h3F)
    ) dut (
        .clk  (clk),
        .rst  (rst),
        .req  (req),
        .we   (we),
        .wide (wide),
        .addr (addr),
        .wdata(wdata),
        .rdata(rdata),
        .ack  (ack),
        .err  (err),
        .busy (busy),
        .sclk (sclk),
        .mosi (mosi),
        .miso (miso),
        .cs_n (cs_n)
    );

endmodule

`default_nettype wire
