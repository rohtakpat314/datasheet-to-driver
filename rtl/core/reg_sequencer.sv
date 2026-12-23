// Runs a small program of register accesses and prints every result over UART.
//
// Program word (18 bits): {opcode[1:0], addr[7:0], arg[7:0]}
//   OP_WRITE  write arg to addr
//   OP_READ   read arg registers starting at addr
//   OP_WAIT   wait arg x WAIT_UNIT clocks
//   OP_JUMP   continue at program address arg
//
// Each access prints one line:   AA<VV  (write)   AA=VV  (read)   AA!  (no ACK)
// Programs are generated per chip; see rtl/programs/.

`default_nettype none

module reg_sequencer #(
    parameter int PC_W      = 5,
    parameter int WAIT_UNIT = 48_000    // clocks per wait unit (4 ms at 12 MHz)
) (
    input  wire            clk,
    input  wire            rst,

    // program ROM
    output logic [PC_W-1:0] pc,
    input  wire     [17:0]  op,

    // register-access port (to i2c_reg_master / spi_reg_master)
    output logic       req,
    output logic       we,
    output logic [7:0] addr,
    output logic [7:0] wdata,
    input  wire  [7:0] rdata,
    input  wire        ack,
    input  wire        err,

    // UART
    output logic       tx_valid,
    output logic [7:0] tx_data,
    input  wire        tx_ready,

    output logic       activity,   // toggles after every access
    output logic       err_seen    // sticky: some access was not acknowledged
);

    localparam logic [1:0] OP_WRITE = 2'd0;
    localparam logic [1:0] OP_READ  = 2'd1;
    localparam logic [1:0] OP_WAIT  = 2'd2;
    localparam logic [1:0] OP_JUMP  = 2'd3;

    localparam logic [2:0] S_FETCH  = 3'd0;
    localparam logic [2:0] S_ISSUE  = 3'd1;
    localparam logic [2:0] S_ACCESS = 3'd2;
    localparam logic [2:0] S_PRINT  = 3'd3;
    localparam logic [2:0] S_WAIT   = 3'd4;

    localparam int UW = (WAIT_UNIT > 1) ? $clog2(WAIT_UNIT) : 1;
    localparam logic [UW-1:0] UNIT_M1 = WAIT_UNIT - 1;

    wire [1:0] opcode  = op[17:16];
    wire [7:0] op_addr = op[15:8];
    wire [7:0] op_arg  = op[7:0];

    logic [2:0]    state;
    logic [7:0]    remaining;  // reads left in a READ burst, or wait units left
    logic [UW-1:0] unit_cnt;
    logic [7:0]    value;
    logic          acc_err;
    logic [2:0]    cidx;       // character index in the output line

    function automatic logic [7:0] hex(input logic [3:0] n);
        hex = (n < 4'd10) ? (8'h30 + n) : (8'h41 + n - 4'd10);
    endfunction

    // Character for position cidx of the current line.
    always_comb begin
        case (cidx)
            3'd0:    tx_data = hex(addr[7:4]);
            3'd1:    tx_data = hex(addr[3:0]);
            3'd2:    tx_data = acc_err ? "!" : (we ? "<" : "=");
            3'd3:    tx_data = acc_err ? 8'h0A : hex(value[7:4]);
            3'd4:    tx_data = hex(value[3:0]);
            default: tx_data = 8'h0A;
        endcase
    end

    wire line_end = acc_err ? (cidx == 3'd3) : (cidx == 3'd5);

    assign tx_valid = (state == S_PRINT);

    always_ff @(posedge clk) begin
        req <= 1'b0;

        if (rst) begin
            state     <= S_FETCH;
            pc        <= '0;
            we        <= 1'b0;
            addr      <= 8'h00;
            wdata     <= 8'h00;
            remaining <= 8'h00;
            unit_cnt  <= '0;
            value     <= 8'h00;
            acc_err   <= 1'b0;
            cidx      <= 3'd0;
            activity  <= 1'b0;
            err_seen  <= 1'b0;
        end else begin
            case (state)
                S_FETCH: begin
                    case (opcode)
                        OP_WRITE: begin
                            we        <= 1'b1;
                            addr      <= op_addr;
                            wdata     <= op_arg;
                            remaining <= 8'd1;
                            state     <= S_ISSUE;
                        end
                        OP_READ: begin
                            we        <= 1'b0;
                            addr      <= op_addr;
                            remaining <= (op_arg == 8'd0) ? 8'd1 : op_arg;
                            state     <= S_ISSUE;
                        end
                        OP_WAIT: begin
                            remaining <= op_arg;
                            unit_cnt  <= UNIT_M1;
                            state     <= S_WAIT;
                        end
                        default: pc <= op_arg[PC_W-1:0];  // OP_JUMP
                    endcase
                end

                S_ISSUE: begin
                    req   <= 1'b1;
                    state <= S_ACCESS;
                end

                S_ACCESS: if (ack) begin
                    value    <= we ? wdata : rdata;
                    acc_err  <= err;
                    err_seen <= err_seen | err;
                    activity <= !activity;
                    cidx     <= 3'd0;
                    state    <= S_PRINT;
                end

                S_PRINT: if (tx_ready) begin
                    if (!line_end) begin
                        cidx <= cidx + 3'd1;
                    end else if (remaining > 8'd1) begin
                        remaining <= remaining - 8'd1;
                        addr      <= addr + 8'd1;
                        state     <= S_ISSUE;
                    end else begin
                        pc    <= pc + 1'b1;
                        state <= S_FETCH;
                    end
                end

                S_WAIT: begin
                    if (remaining == 8'd0) begin
                        pc    <= pc + 1'b1;
                        state <= S_FETCH;
                    end else if (unit_cnt == '0) begin
                        unit_cnt  <= UNIT_M1;
                        remaining <= remaining - 8'd1;
                    end else begin
                        unit_cnt <= unit_cnt - 1'b1;
                    end
                end

                default: state <= S_FETCH;
            endcase
        end
    end

endmodule

`default_nettype wire
