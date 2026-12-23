// BME280 sensor system: program ROM + sequencer + I2C master + UART.
// Board-independent; the board top adds pins, reset and LEDs.

`default_nettype none

// Program ROM module: the hand-written BME280 one by default, or a generated
// <chip>_program selected with +define+SENSOR_PROGRAM=<chip>_program.
`ifndef SENSOR_PROGRAM
`define SENSOR_PROGRAM bme280_program
`endif

module sensor_system #(
    parameter int         CLK_HZ    = 12_000_000,
    parameter int         I2C_HZ    = 100_000,
    parameter int         BAUD      = 115_200,
    parameter int         WAIT_UNIT = 48_000,
    parameter logic [6:0] DEV_ADDR  = 7'h76
) (
    input  wire  clk,
    input  wire  rst,

    input  wire  scl_i,
    input  wire  sda_i,
    output logic scl_oe,
    output logic sda_oe,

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

    i2c_reg_master #(.CLK_HZ(CLK_HZ), .I2C_HZ(I2C_HZ), .DEV_ADDR(DEV_ADDR)) u_i2c (
        .clk(clk), .rst(rst),
        .req(req), .we(we), .wide(wide), .addr(addr), .wdata(wdata),
        .rdata(rdata), .ack(ack), .err(err), .busy(busy),
        .scl_i(scl_i), .sda_i(sda_i), .scl_oe(scl_oe), .sda_oe(sda_oe)
    );

    uart_tx #(.CLK_HZ(CLK_HZ), .BAUD(BAUD)) u_uart (
        .clk(clk), .rst(rst),
        .valid(tx_valid), .data(tx_data), .ready(tx_ready), .tx(uart_tx)
    );

endmodule

`default_nettype wire
