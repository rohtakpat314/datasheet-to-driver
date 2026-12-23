// iCEBreaker (iCE40UP5K) top: BME280 on PMOD1A over I2C, readings over USB UART.
//
//   P1A1 = SCL, P1A2 = SDA (open drain through SB_IO, weak internal pull-ups on;
//   most BME280 breakouts also have 4.7k-10k pull-ups, which I2C needs)
//   TX   = FPGA -> FTDI -> PC serial port, 115200 8N1
//   LEDG = blinks with I2C activity; LEDR = on if any access was NACKed
//   BTN  = reset

`default_nettype none

// 7-bit I2C address of the sensor; the build script sets it for generated drivers.
`ifndef SENSOR_I2C_ADDR
`define SENSOR_I2C_ADDR 7'h76
`endif

module top_icebreaker (
    input  wire CLK,      // 12 MHz
    input  wire BTN_N,
    output wire TX,
    output wire LEDR_N,
    output wire LEDG_N,
    inout  wire P1A1,     // SCL
    inout  wire P1A2      // SDA
);

    wire clk = CLK;

    // Power-on reset, held while the button is pressed.
    logic [7:0] por = 8'd0;
    logic [1:0] btn_sync = 2'b11;
    logic       rst = 1'b1;     // a flop, so reset fan-out starts at a register
    always_ff @(posedge clk) begin
        btn_sync <= {btn_sync[0], BTN_N};
        if (!btn_sync[1])      por <= 8'd0;
        else if (por != 8'hFF) por <= por + 8'd1;
        rst <= (por != 8'hFF);
    end

    // Open-drain I2C pins: output enable pulls low, input is synchronized.
    wire scl_oe, sda_oe, scl_pin, sda_pin;

    SB_IO #(.PIN_TYPE(6'b1010_01), .PULLUP(1'b1)) io_scl (
        .PACKAGE_PIN  (P1A1),
        .OUTPUT_ENABLE(scl_oe),
        .D_OUT_0      (1'b0),
        .D_IN_0       (scl_pin)
    );

    SB_IO #(.PIN_TYPE(6'b1010_01), .PULLUP(1'b1)) io_sda (
        .PACKAGE_PIN  (P1A2),
        .OUTPUT_ENABLE(sda_oe),
        .D_OUT_0      (1'b0),
        .D_IN_0       (sda_pin)
    );

    logic [1:0] scl_sync = 2'b11, sda_sync = 2'b11;
    always_ff @(posedge clk) begin
        scl_sync <= {scl_sync[0], scl_pin};
        sda_sync <= {sda_sync[0], sda_pin};
    end

    wire activity, err_seen;

    sensor_system #(
        .CLK_HZ   (12_000_000),
        .I2C_HZ   (100_000),
        .BAUD     (115_200),
        .WAIT_UNIT(48_000),     // 4 ms
        .DEV_ADDR (`SENSOR_I2C_ADDR)  // BME280: 0x77 if the breakout's SDO pin is tied high
    ) u_sys (
        .clk     (clk),
        .rst     (rst),
        .scl_i   (scl_sync[1]),
        .sda_i   (sda_sync[1]),
        .scl_oe  (scl_oe),
        .sda_oe  (sda_oe),
        .uart_tx (TX),
        .activity(activity),
        .err_seen(err_seen)
    );

    assign LEDG_N = !activity;
    assign LEDR_N = !err_seen;

endmodule

`default_nettype wire
