// Single-register read/write over I2C.
//
// Write: START, DEV+W, REG, DATA, STOP
// Read:  START, DEV+W, REG, repeated START, DEV+R, DATA (NACK), STOP
//
// A missing ACK at any byte sets err, ends the access with a STOP, and pulses
// ack. This is the register-access port that generated controllers drive.

`default_nettype none

module i2c_reg_master #(
    parameter int         CLK_HZ   = 12_000_000,
    parameter int         I2C_HZ   = 100_000,
    parameter logic [6:0] DEV_ADDR = 7'h76
) (
    input  wire        clk,
    input  wire        rst,

    input  wire        req,     // one-cycle pulse, accepted when !busy
    input  wire        we,
    input  wire  [7:0] addr,
    input  wire  [7:0] wdata,
    output logic [7:0] rdata,
    output logic       ack,     // one-cycle pulse at the end of an access
    output logic       err,     // valid with ack: target did not acknowledge
    output logic       busy,

    input  wire        scl_i,
    input  wire        sda_i,
    output logic       scl_oe,
    output logic       sda_oe
);

    localparam int DIV = (CLK_HZ / (4 * I2C_HZ) > 0) ? CLK_HZ / (4 * I2C_HZ) : 1;

    localparam logic [1:0] CMD_START = 2'd0;
    localparam logic [1:0] CMD_STOP  = 2'd1;
    localparam logic [1:0] CMD_WRITE = 2'd2;
    localparam logic [1:0] CMD_READ  = 2'd3;

    localparam logic [3:0] S_IDLE   = 4'd0;
    localparam logic [3:0] S_START  = 4'd1;
    localparam logic [3:0] S_DEVW   = 4'd2;
    localparam logic [3:0] S_REG    = 4'd3;
    localparam logic [3:0] S_WDATA  = 4'd4;
    localparam logic [3:0] S_RSTART = 4'd5;
    localparam logic [3:0] S_DEVR   = 4'd6;
    localparam logic [3:0] S_RDATA  = 4'd7;
    localparam logic [3:0] S_STOP   = 4'd8;

    logic [3:0] state;
    logic       issued;
    logic       we_q;
    logic [7:0] addr_q, wdata_q;

    logic       cmd_valid;
    logic [1:0] cmd;
    logic [7:0] cmd_byte;
    logic       cmd_nack;
    logic       eng_busy, eng_done, eng_rx_ack;
    logic [7:0] eng_rx_byte;

    i2c_byte_engine #(.DIV(DIV)) u_engine (
        .clk      (clk),
        .rst      (rst),
        .cmd_valid(cmd_valid),
        .cmd      (cmd),
        .cmd_byte (cmd_byte),
        .cmd_nack (cmd_nack),
        .busy     (eng_busy),
        .done     (eng_done),
        .rx_byte  (eng_rx_byte),
        .rx_ack   (eng_rx_ack),
        .scl_i    (scl_i),
        .sda_i    (sda_i),
        .scl_oe   (scl_oe),
        .sda_oe   (sda_oe)
    );

    // Command for the current state.
    always_comb begin
        cmd      = CMD_WRITE;
        cmd_byte = 8'h00;
        cmd_nack = 1'b0;
        case (state)
            S_START, S_RSTART: cmd = CMD_START;
            S_DEVW:   cmd_byte = {DEV_ADDR, 1'b0};
            S_REG:    cmd_byte = addr_q;
            S_WDATA:  cmd_byte = wdata_q;
            S_DEVR:   cmd_byte = {DEV_ADDR, 1'b1};
            S_RDATA:  begin cmd = CMD_READ; cmd_nack = 1'b1; end
            S_STOP:   cmd = CMD_STOP;
            default:  ;
        endcase
    end

    assign busy = (state != S_IDLE);

    always_ff @(posedge clk) begin
        ack       <= 1'b0;
        cmd_valid <= 1'b0;

        if (rst) begin
            state   <= S_IDLE;
            issued  <= 1'b0;
            err     <= 1'b0;
            rdata   <= 8'h00;
            we_q    <= 1'b0;
            addr_q  <= 8'h00;
            wdata_q <= 8'h00;
        end else if (state == S_IDLE) begin
            if (req) begin
                we_q    <= we;
                addr_q  <= addr;
                wdata_q <= wdata;
                err     <= 1'b0;
                state   <= S_START;
            end
        end else if (!issued) begin
            cmd_valid <= 1'b1;
            issued    <= 1'b1;
        end else if (eng_done) begin
            issued <= 1'b0;
            case (state)
                S_START:  state <= S_DEVW;
                S_DEVW:   if (eng_rx_ack) state <= S_REG;
                          else begin err <= 1'b1; state <= S_STOP; end
                S_REG:    if (!eng_rx_ack) begin err <= 1'b1; state <= S_STOP; end
                          else state <= we_q ? S_WDATA : S_RSTART;
                S_WDATA:  begin
                              if (!eng_rx_ack) err <= 1'b1;
                              state <= S_STOP;
                          end
                S_RSTART: state <= S_DEVR;
                S_DEVR:   if (eng_rx_ack) state <= S_RDATA;
                          else begin err <= 1'b1; state <= S_STOP; end
                S_RDATA:  begin rdata <= eng_rx_byte; state <= S_STOP; end
                S_STOP:   begin ack <= 1'b1; state <= S_IDLE; end
                default:  state <= S_IDLE;
            endcase
        end
    end

endmodule

`default_nettype wire
