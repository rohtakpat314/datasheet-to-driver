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
    input  wire  [4:0]  pc,
    output logic [17:0] op
);

    localparam logic [1:0] WR = 2'd0, RD = 2'd1, WT = 2'd2, JP = 2'd3;

    always_comb begin
        case (pc)
            5'd0:    op = {WT, 8'h00, 8'd5};     // power-up settle: 5 units
            5'd1:    op = {WR, 8'hF2, 8'h01};    // ctrl_hum
            5'd2:    op = {WR, 8'hF4, 8'h27};    // ctrl_meas
            5'd3:    op = {RD, 8'hD0, 8'd1};     // chip_id
            5'd4:    op = {RD, 8'h88, 8'd26};    // calibration block 1
            5'd5:    op = {RD, 8'hE1, 8'd7};     // calibration block 2
            5'd6:    op = {RD, 8'hF7, 8'd8};     // raw data   <- loop start
            5'd7:    op = {WT, 8'h00, 8'd250};   // 250 units (1 s at 4 ms/unit)
            default: op = {JP, 8'h00, 8'd6};     // back to raw data
        endcase
    end

endmodule

`default_nettype wire
