// Open-drain I2C byte engine.
//
// Executes one command at a time: START (also used for repeated START), STOP,
// WRITE a byte and capture the target's ACK, or READ a byte and send ACK/NACK.
//
// Each bit takes four quarter-periods of DIV clocks:
//   q0: SCL low, set SDA      q1: release SCL
//   q2: SCL high, sample SDA  q3: pull SCL low
// At q2 the engine waits while SCL is still held low (clock stretching).
//
// *_oe = 1 pulls the line low; 0 releases it (pulled up externally).

`default_nettype none

module i2c_byte_engine #(
    parameter int DIV = 30  // clocks per quarter SCL period: CLK_HZ / (4 * I2C_HZ)
) (
    input  wire             clk,
    input  wire             rst,        // synchronous, active high

    input  wire             cmd_valid,  // accepted when !busy
    input  wire       [1:0] cmd,
    input  wire       [7:0] cmd_byte,   // WRITE: byte to send
    input  wire             cmd_nack,   // READ: 1 = send NACK after the byte
    output logic            busy,
    output logic            done,       // one-cycle pulse when a command finishes
    output logic [7:0]      rx_byte,    // READ: byte received
    output logic            rx_ack,     // WRITE: 1 = target acknowledged

    input  wire             scl_i,
    input  wire             sda_i,
    output logic            scl_oe,
    output logic            sda_oe
);

    localparam logic [1:0] CMD_START = 2'd0;
    localparam logic [1:0] CMD_STOP  = 2'd1;
    localparam logic [1:0] CMD_WRITE = 2'd2;
    localparam logic [1:0] CMD_READ  = 2'd3;

    localparam int CW = (DIV > 1) ? $clog2(DIV) : 1;
    localparam logic [CW-1:0] DIV_M1 = DIV - 1;

    logic [1:0]    cmd_q;
    logic [7:0]    shreg;
    logic          nack_q;
    logic [3:0]    bitn;   // 0..7 data bits, 8 = ACK bit
    logic [1:0]    q;
    logic [CW-1:0] cnt;

    wire is_bits  = (cmd_q == CMD_WRITE) || (cmd_q == CMD_READ);
    wire stretch  = (q == 2'd2) && !scl_i;  // target still holding SCL low

    assign rx_byte = shreg;

    always_ff @(posedge clk) begin
        done <= 1'b0;

        if (rst) begin
            busy   <= 1'b0;
            scl_oe <= 1'b0;
            sda_oe <= 1'b0;
            cnt    <= '0;
            q      <= 2'd0;
            bitn   <= 4'd0;
            rx_ack <= 1'b0;
            shreg  <= 8'h00;
            cmd_q  <= CMD_START;
            nack_q <= 1'b0;
        end else if (!busy) begin
            if (cmd_valid) begin
                busy   <= 1'b1;
                cmd_q  <= cmd;
                shreg  <= cmd_byte;
                nack_q <= cmd_nack;
                bitn   <= 4'd0;
                q      <= 2'd0;
                cnt    <= '0;
            end
        end else if (cnt != '0) begin
            cnt <= cnt - 1'b1;
        end else if (!stretch) begin
            cnt <= DIV_M1;
            q   <= q + 2'd1;

            case (q)
                2'd0: begin
                    if (cmd_q == CMD_START) begin
                        sda_oe <= 1'b0;                  // SDA high before START
                    end else if (cmd_q == CMD_STOP) begin
                        scl_oe <= 1'b1;
                        sda_oe <= 1'b1;                  // SDA low before STOP
                    end else begin
                        scl_oe <= 1'b1;
                        if (bitn == 4'd8)
                            sda_oe <= (cmd_q == CMD_READ) ? !nack_q : 1'b0;
                        else
                            sda_oe <= (cmd_q == CMD_WRITE) ? !shreg[7] : 1'b0;
                    end
                end

                2'd1: scl_oe <= 1'b0;                    // release SCL

                2'd2: begin
                    if (cmd_q == CMD_START)
                        sda_oe <= 1'b1;                  // SDA falls while SCL high
                    else if (cmd_q == CMD_STOP)
                        sda_oe <= 1'b0;                  // SDA rises while SCL high
                    else if (bitn == 4'd8)
                        rx_ack <= !sda_i;
                    else
                        shreg <= {shreg[6:0], sda_i};
                end

                2'd3: begin
                    if (cmd_q != CMD_STOP)
                        scl_oe <= 1'b1;                  // SCL low; bus stays owned
                    if (!is_bits || bitn == 4'd8) begin
                        busy <= 1'b0;
                        done <= 1'b1;
                    end else begin
                        bitn <= bitn + 4'd1;
                    end
                end
            endcase
        end
    end

endmodule

`default_nettype wire
