// SPI sensor system: program ROM + sequencer + SPI master + UART.
// Same structure as sensor_system (I2C); the SPI mode and command-byte layout
// are parameters, filled in from the datasheet by the generated <chip>_system.

`default_nettype none

`ifndef SENSOR_PROGRAM
`define SENSOR_PROGRAM adxl345_program
`endif

module spi_sensor_system #(
    parameter int         CLK_HZ     = 12_000_000,
    parameter int         SPI_HZ     = 1_000_000,
    parameter bit         CPOL       = 1'b1,
    parameter bit         CPHA       = 1'b1,
    parameter logic [7:0] READ_FLAG  = 8'h80,
    parameter logic [7:0] WRITE_FLAG = 8'h00,
    parameter logic [7:0] ADDR_MASK  = 8'h3F,
    parameter int         BAUD       = 115_200,
    parameter int         WAIT_UNIT  = 48_000
) (
    input  wire  clk,
    input  wire  rst,

    output logic sclk,
    output logic mosi,
    input  wire  miso,
    output logic cs_n,

    output logic uart_tx,
    output logic activity,
    output logic err_seen
);

    logic [7:0]  pc;
    logic [26:0] op;
    logic        req, we, wide, ack, err, busy;
    logic [7:0]  addr;
    logic [15:0] wdata, rdata;
    logic        tx_valid, tx_ready;
    logic [7:0]  tx_data;

    `SENSOR_PROGRAM u_program (.pc(pc), .op(op));

    reg_sequencer #(.PC_W(8), .WAIT_UNIT(WAIT_UNIT)) u_seq (
        .clk(clk), .rst(rst),
        .pc(pc), .op(op),
        .req(req), .we(we), .wide(wide), .addr(addr), .wdata(wdata),
        .rdata(rdata), .ack(ack), .err(err),
        .tx_valid(tx_valid), .tx_data(tx_data), .tx_ready(tx_ready),
        .activity(activity), .err_seen(err_seen)
    );

    spi_reg_master #(
        .CLK_HZ(CLK_HZ), .SPI_HZ(SPI_HZ), .CPOL(CPOL), .CPHA(CPHA),
        .READ_FLAG(READ_FLAG), .WRITE_FLAG(WRITE_FLAG), .ADDR_MASK(ADDR_MASK)
    ) u_spi (
        .clk(clk), .rst(rst),
        .req(req), .we(we), .wide(wide), .addr(addr), .wdata(wdata),
        .rdata(rdata), .ack(ack), .err(err), .busy(busy),
        .sclk(sclk), .mosi(mosi), .miso(miso), .cs_n(cs_n)
    );

    uart_tx #(.CLK_HZ(CLK_HZ), .BAUD(BAUD)) u_uart (
        .clk(clk), .rst(rst),
        .valid(tx_valid), .data(tx_data), .ready(tx_ready), .tx(uart_tx)
    );

endmodule

`default_nettype wire
