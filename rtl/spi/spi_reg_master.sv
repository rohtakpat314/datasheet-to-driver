// Single-register read/write over SPI, any mode (CPOL/CPHA), 8- or 16-bit registers.
//
// One access = CS low, 16 SCLK cycles (24 with wide = 1), CS high:
//   byte 0 (command): (addr & ADDR_MASK) | (READ_FLAG or WRITE_FLAG)
//   byte 1 (data):    write: wdata on MOSI    read: rdata from MISO
//   byte 2 (wide):    the low byte; byte 1 is then [15:8]
//
// The command-byte layout is a parameter so generated controllers can fill it
// in from the datasheet, e.g.
//   ADXL345: READ_FLAG 8'h80, WRITE_FLAG 8'h00, ADDR_MASK 8'h3F (bit 6 = MB)
//   BME280:  READ_FLAG 8'h80, WRITE_FLAG 8'h00, ADDR_MASK 8'h7F
//
// SPI has no acknowledge, so err is always 0; the port matches i2c_reg_master.
// MISO is sampled directly: it has been stable for DIV clocks at the sample
// edge, so DIV >= 2 is recommended on hardware.

`default_nettype none

module spi_reg_master #(
    parameter int         CLK_HZ     = 12_000_000,
    parameter int         SPI_HZ     = 1_000_000,
    parameter bit         CPOL       = 1'b1,
    parameter bit         CPHA       = 1'b1,
    parameter logic [7:0] READ_FLAG  = 8'h80,
    parameter logic [7:0] WRITE_FLAG = 8'h00,
    parameter logic [7:0] ADDR_MASK  = 8'h3F
) (
    input  wire        clk,
    input  wire        rst,

    input  wire        req,
    input  wire        we,
    input  wire        wide,    // 1: two data bytes (16-bit register)
    input  wire  [7:0] addr,
    input  wire  [15:0] wdata,
    output logic [15:0] rdata,
    output logic       ack,
    output logic       err,
    output logic       busy,

    output logic       sclk,
    output logic       mosi,
    input  wire        miso,
    output logic       cs_n
);

    // Clocks per half SCLK period, rounded up so SCLK never exceeds SPI_HZ
    // (12 MHz / 5 MHz would otherwise give DIV 1 and a 6 MHz SCLK).
    localparam int DIV = ((CLK_HZ + 2 * SPI_HZ - 1) / (2 * SPI_HZ) > 0) ?
                         (CLK_HZ + 2 * SPI_HZ - 1) / (2 * SPI_HZ) : 1;
    localparam int CW  = (DIV > 1) ? $clog2(DIV) : 1;
    localparam logic [CW-1:0] DIV_M1 = DIV - 1;

    localparam logic [2:0] S_IDLE  = 3'd0;
    localparam logic [2:0] S_SETUP = 3'd1;  // CS low before the first edge
    localparam logic [2:0] S_XFER  = 3'd2;  // 32 SCLK edges (48 when wide)
    localparam logic [2:0] S_HOLD  = 3'd3;  // CS low after the last edge
    localparam logic [2:0] S_GAP   = 3'd4;  // CS high before the next access

    logic [2:0]    state;
    logic [CW-1:0] cnt;
    logic [5:0]    edges;
    logic          wide_q;
    logic [23:0]   tx;
    logic [15:0]   rx;

    wire [7:0] cmd_byte = (addr & ADDR_MASK) | (we ? WRITE_FLAG : READ_FLAG);

    // Edge 0, 2, 4... leaves the idle level (leading); odd edges return (trailing).
    wire leading     = !edges[0];
    wire sample_edge = CPHA ? !leading : leading;

    assign err  = 1'b0;
    assign busy = (state != S_IDLE);

    always_ff @(posedge clk) begin
        ack <= 1'b0;

        if (rst) begin
            state <= S_IDLE;
            cnt   <= '0;
            edges <= '0;
            wide_q <= 1'b0;
            tx    <= '0;
            rx    <= '0;
            rdata <= '0;
            sclk  <= CPOL;
            mosi  <= 1'b0;
            cs_n  <= 1'b1;
        end else begin
            case (state)
                S_IDLE: if (req) begin
                    // Data bytes go out MSB first: wide sends wdata[15:8] then [7:0].
                    tx    <= wide ? {cmd_byte, we ? wdata : 16'h0000}
                                  : {cmd_byte, we ? wdata[7:0] : 8'h00, 8'h00};
                    wide_q <= wide;
                    cs_n  <= 1'b0;
                    sclk  <= CPOL;
                    mosi  <= CPHA ? 1'b0 : cmd_byte[7];  // CPHA 0: first bit before first edge
                    edges <= '0;
                    cnt   <= DIV_M1;
                    state <= S_SETUP;
                end

                S_SETUP: begin
                    if (cnt == '0) state <= S_XFER;
                    else           cnt   <= cnt - 1'b1;
                end

                S_XFER: begin
                    if (cnt != '0) begin
                        cnt <= cnt - 1'b1;
                    end else begin
                        cnt   <= DIV_M1;
                        sclk  <= !sclk;
                        edges <= edges + 6'd1;
                        if (sample_edge) begin
                            rx <= {rx[14:0], miso};
                        end else if (CPHA) begin
                            mosi <= tx[23];                   // leading: drive this bit
                            tx   <= {tx[22:0], 1'b0};
                        end else begin
                            mosi <= tx[22];                   // trailing: drive the next bit
                            tx   <= {tx[22:0], 1'b0};
                        end
                        if (edges == (wide_q ? 6'd47 : 6'd31)) state <= S_HOLD;
                    end
                end

                S_HOLD: begin
                    if (cnt != '0) cnt <= cnt - 1'b1;
                    else begin
                        cs_n  <= 1'b1;
                        cnt   <= DIV_M1;
                        state <= S_GAP;
                    end
                end

                S_GAP: begin
                    if (cnt != '0) cnt <= cnt - 1'b1;
                    else begin
                        rdata <= wide_q ? rx : {8'h00, rx[7:0]};
                        ack   <= 1'b1;
                        state <= S_IDLE;
                    end
                end

                default: state <= S_IDLE;
            endcase
        end
    end

endmodule

`default_nettype wire
