// BME280 bring-up program for reg_sequencer.
// Hand-written for phase 1; later phases generate this file from the IR.
//
// Register addresses and values are from the BME280 datasheet memory map:
//   0xF2 ctrl_hum  = 0x01  humidity oversampling x1 (takes effect on the ctrl_meas write)
//   0xF4 ctrl_meas = 0x27  temperature x1, pressure x1, normal mode
//   0xD0 chip_id   = 0x60
//   0x88..0xA1     calibration T1..P9, H1 (26 bytes)
//   0xE1..0xE7     calibration H2..H6 (7 bytes)
//   0xF7..0xFE     raw pressure, temperature, humidity (8 bytes)

`default_nettype none

module bme280_program (
    input  wire  [7:0]  pc,
    output logic [26:0] op
);

    localparam logic [1:0] WR = 2'd0, RD = 2'd1, WT = 2'd2, JP = 2'd3;
    localparam logic       B8 = 1'b0;  // 8-bit accesses

    always_comb begin
        case (pc)
            8'd0:    op = {WT, B8, 8'h00, 16'd5};     // power-up settle: 5 units
            8'd1:    op = {WR, B8, 8'hF2, 16'h01};    // ctrl_hum
            8'd2:    op = {WR, B8, 8'hF4, 16'h27};    // ctrl_meas
            8'd3:    op = {RD, B8, 8'hD0, 16'd1};     // chip_id
            8'd4:    op = {RD, B8, 8'h88, 16'd26};    // calibration block 1
            8'd5:    op = {RD, B8, 8'hE1, 16'd7};     // calibration block 2
            8'd6:    op = {RD, B8, 8'hF7, 16'd8};     // raw data   <- loop start
            8'd7:    op = {WT, B8, 8'h00, 16'd250};   // 250 units (1 s at 4 ms/unit)
            default: op = {JP, B8, 8'h00, 16'd6};     // back to raw data
        endcase
    end

endmodule

`default_nettype wire
