// Terasic DE1-SoC (Cyclone V 5CSEMA5F31C6) top: an I2C sensor on GPIO_0 (JP1),
// readings out over a 3.3 V USB-serial adapter.
//
//   GPIO_0[0] = SCL   (JP1 pin 1)   open drain, weak pull-up on; the sensor
//   GPIO_0[1] = SDA   (JP1 pin 2)   breakout should have 4.7k-10k pull-ups too
//   GPIO_0[2] = TX    (JP1 pin 3)   -> adapter RX, 115200 8N1
//   LEDR[0]   = toggles with every bus access
//   LEDR[1]   = on if any access was not acknowledged
//   KEY[0]    = reset (push button, active low)
//
// The DE1-SoC's own USB-UART is wired to the ARM (HPS) side, not the FPGA,
// so a separate 3.3 V adapter carries the serial data.
//
// Port names match Terasic's, so the board's official .qsf pin file works too.
// Only the pins used are ports, so nothing unassigned gets placed by the fitter.

`default_nettype none

// 7-bit I2C address of the sensor; the build script sets it for generated drivers.
`ifndef SENSOR_I2C_ADDR
`define SENSOR_I2C_ADDR 7'h76
`endif

module top_de1soc #(
    parameter int CLK_HZ    = 50_000_000,
    parameter int I2C_HZ    = 100_000,
    parameter int BAUD      = 115_200,
    parameter int WAIT_UNIT = 200_000          // 4 ms at 50 MHz
) (
    input  wire       CLOCK_50,
    input  wire [0:0] KEY,
    output wire [1:0] LEDR,
    inout  wire [2:0] GPIO_0
);

    wire clk = CLOCK_50;

    // Power-on reset, held while KEY[0] is pressed.
    logic [7:0] por = 8'd0;
    logic [1:0] key_sync = 2'b11;
    logic       rst = 1'b1;
    always_ff @(posedge clk) begin
        key_sync <= {key_sync[0], KEY[0]};
        if (!key_sync[1])      por <= 8'd0;
        else if (por != 8'hFF) por <= por + 8'd1;
        rst <= (por != 8'hFF);
    end

    // Open-drain I2C: drive low or let go; inputs are synchronized.
    wire scl_oe, sda_oe, tx;
    assign GPIO_0[0] = scl_oe ? 1'b0 : 1'bz;
    assign GPIO_0[1] = sda_oe ? 1'b0 : 1'bz;
    assign GPIO_0[2] = tx;

    logic [1:0] scl_sync = 2'b11, sda_sync = 2'b11;
    always_ff @(posedge clk) begin
        scl_sync <= {scl_sync[0], GPIO_0[0]};
        sda_sync <= {sda_sync[0], GPIO_0[1]};
    end

    wire activity, err_seen;

    sensor_system #(
        .CLK_HZ   (CLK_HZ),
        .I2C_HZ   (I2C_HZ),
        .BAUD     (BAUD),
        .WAIT_UNIT(WAIT_UNIT),
        .DEV_ADDR (`SENSOR_I2C_ADDR)
    ) u_sys (
        .clk     (clk),
        .rst     (rst),
        .scl_i   (scl_sync[1]),
        .sda_i   (sda_sync[1]),
        .scl_oe  (scl_oe),
        .sda_oe  (sda_oe),
        .uart_tx (tx),
        .activity(activity),
        .err_seen(err_seen)
    );

    assign LEDR[0] = activity;     // DE1-SoC LEDs are active high
    assign LEDR[1] = err_seen;

endmodule

`default_nettype wire
