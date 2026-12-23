// iCEBreaker (iCE40UP5K) top for SPI sensors: a generated <chip>_system on
// PMOD1A, readings over USB UART. The system is chosen with
// +define+SENSOR_SYSTEM=<chip>_system (default adxl345_system).
//
//   PMOD1A, standard SPI PMOD order:
//     P1A1 = CS_N, P1A2 = MOSI (SDI), P1A3 = MISO (SDO), P1A4 = SCLK
//   TX   = FPGA -> FTDI -> PC serial port, 115200 8N1
//   LEDG = blinks with bus activity; LEDR = on if the sequencer saw an error
//   BTN  = reset
//
// MISO is not synchronized: spi_reg_master samples it DIV clocks after the
// chip drives it, which is the timing margin (see spi_reg_master.sv).

`default_nettype none

`ifndef SENSOR_SYSTEM
`define SENSOR_SYSTEM adxl345_system
`endif

module top_icebreaker_spi (
    input  wire CLK,      // 12 MHz
    input  wire BTN_N,
    output wire TX,
    output wire LEDR_N,
    output wire LEDG_N,
    output wire P1A1,     // CS_N
    output wire P1A2,     // MOSI
    input  wire P1A3,     // MISO
    output wire P1A4      // SCLK
);

    wire clk = CLK;

    // Power-on reset, held while the button is pressed.
    logic [7:0] por = 8'd0;
    logic [1:0] btn_sync = 2'b11;
    always_ff @(posedge clk) begin
        btn_sync <= {btn_sync[0], BTN_N};
        if (!btn_sync[1])      por <= 8'd0;
        else if (por != 8'hFF) por <= por + 8'd1;
    end
    wire rst = (por != 8'hFF);

    wire activity, err_seen;

    `SENSOR_SYSTEM #(
        .CLK_HZ   (12_000_000),
        .BAUD     (115_200),
        .WAIT_UNIT(48_000)      // 4 ms
    ) u_sys (
        .clk     (clk),
        .rst     (rst),
        .sclk    (P1A4),
        .mosi    (P1A2),
        .miso    (P1A3),
        .cs_n    (P1A1),
        .uart_tx (TX),
        .activity(activity),
        .err_seen(err_seen)
    );

    assign LEDG_N = !activity;
    assign LEDR_N = !err_seen;

endmodule

`default_nettype wire
