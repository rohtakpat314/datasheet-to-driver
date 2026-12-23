// 8N1 UART transmitter.

`default_nettype none

module uart_tx #(
    parameter int CLK_HZ = 12_000_000,
    parameter int BAUD   = 115_200
) (
    input  wire       clk,
    input  wire       rst,
    input  wire       valid,   // accepted when ready
    input  wire [7:0] data,
    output logic      ready,
    output logic      tx
);

    localparam int DIV = (CLK_HZ + BAUD / 2) / BAUD;  // rounded clocks per bit
    localparam int CW  = $clog2(DIV);
    localparam logic [CW-1:0] DIV_M1 = DIV - 1;

    logic [9:0]    shreg;   // {stop, data[7:0], start}, LSB first
    logic [3:0]    bits;    // steps left: 10 bits + 1 step that ends the stop bit
    logic [CW-1:0] cnt;

    // ready == (bits == 0), kept as a flop so the sender's handshake logic
    // starts at a register (timing). It changes on the same edges bits does.

    always_ff @(posedge clk) begin
        if (rst) begin
            tx    <= 1'b1;
            ready <= 1'b1;
            bits  <= 4'd0;
            cnt   <= '0;
            shreg <= '1;
        end else if (ready) begin
            if (valid) begin
                shreg <= {1'b1, data, 1'b0};
                bits  <= 4'd11;
                ready <= 1'b0;
                cnt   <= '0;
            end
        end else if (cnt != '0) begin
            cnt <= cnt - 1'b1;
        end else begin
            tx    <= shreg[0];
            shreg <= {1'b1, shreg[9:1]};
            bits  <= bits - 4'd1;
            ready <= (bits == 4'd1);
            cnt   <= DIV_M1;
        end
    end

endmodule

`default_nettype wire
