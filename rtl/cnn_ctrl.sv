// cnn_ctrl: PS<->PL bridge for the Tiny CNN.
//
// The PS (Linux) shares a 64 KiB BRAM with this block through an AXI BRAM
// controller (see fpga/vivado/cnn_axi). Port B of that BRAM is exposed below.
// Layout, in 32-bit words (port B uses byte addresses = word index * 4):
//   0x000..0x0FF  ( 0..255): input tensor, 1024 bytes, little-endian packed.
//   0x100          (256)   : CTRL   bit0 = START (PS writes 1; FSM clears).
//   0x101          (257)   : STATUS bit0 = DONE, bit1 = BUSY.
//   0x102          (258)   : LABEL  (bits 7:0).
//   0x103          (259)   : SCORE0 (signed, label 0 = PRESENT).
//   0x104          (260)   : SCORE1 (signed, label 1 = MISSING).
//   0x105..0x106  (261..262): first/last tensor word seen on port B.
//   0x107..0x108  (263..264): GAP channel 0 and FC bias 0 seen by CNN.
//
// Flow: FSM polls CTRL. On START it clears CTRL, sets BUSY, streams the
// 256 words out of the BRAM into cnn_top's input RAM (one byte per cycle),
// pulses cnn_top start, waits for done, then writes LABEL/SCORE0/SCORE1 and
// DONE back into the BRAM.
//
// The BRAM read has a 1-clock latency (blk_mem_gen unregistered output): the
// address must be held for one full cycle, then doutb is valid on the next
// edge. The read FSM therefore holds bram_addr across READ_WORD and HOLD,
// and latches doutb on the edge after HOLD.

module cnn_ctrl (
  input  logic        clk,
  input  logic        rst_n,

  // BRAM port B (32-bit data, byte-addressed ADDR).
  output logic        bram_en,
  output logic [3:0]  bram_we,
  output logic [31:0] bram_addr,
  output logic [31:0] bram_din,
  input  logic [31:0] bram_dout,

  output logic [3:0]  led
);

  localparam logic [31:0] A_TENSOR_BASE = 32'h000;
  localparam logic [31:0] A_CTRL   = 32'h400;
  localparam logic [31:0] A_STATUS = 32'h404;
  localparam logic [31:0] A_LABEL  = 32'h408;
  localparam logic [31:0] A_SCORE0 = 32'h40c;
  localparam logic [31:0] A_SCORE1 = 32'h410;
  localparam logic [31:0] A_DEBUG_FIRST = 32'h414;
  localparam logic [31:0] A_DEBUG_LAST  = 32'h418;
  localparam logic [31:0] A_DEBUG_GAP0  = 32'h41c;
  localparam logic [31:0] A_DEBUG_BIAS0 = 32'h420;

  typedef enum logic [4:0] {
    S_IDLE,         // drive CTRL address
    S_POLL_WAIT,    // wait for synchronous BRAM read
    S_POLL_CTRL,    // sample CTRL
    S_CLR_CTRL,     // write CTRL = 0
    S_SET_BUSY,     // write STATUS = BUSY
    S_READ_WORD,    // drive addrb = tensor_base + word_idx*4 (byte address)
    S_READ_HOLD,    // hold addrb (BRAM read latency)
    S_READ_LATCH,   // word_reg = doutb
    S_WRITE_BYTES,  // stream 4 bytes into cnn_top input RAM
    S_START_CNN,
    S_WAIT_CNN,
    S_STORE_LABEL,
    S_STORE_SCORE0,
    S_STORE_SCORE1,
    S_STORE_DEBUG_FIRST,
    S_STORE_DEBUG_LAST,
    S_STORE_DEBUG_GAP0,
    S_STORE_DEBUG_BIAS0,
    S_STORE_STATUS
  } state_t;

  state_t state;
  logic [31:0] word_reg;
  logic [31:0] debug_first;
  logic [31:0] debug_last;
  logic signed [31:0] debug_gap0;
  logic signed [31:0] debug_bias0;
  logic [7:0]  word_idx;
  logic [1:0]  byte_idx;
  logic [3:0]  led_reg;

  logic        cnn_in_we;
  logic [9:0]  cnn_in_waddr;
  logic [7:0]  cnn_in_wdata;
  logic        cnn_start;
  logic        cnn_busy;
  logic        cnn_done;
  logic [7:0]  cnn_label;
  logic signed [31:0] cnn_score0;
  logic signed [31:0] cnn_score1;
  logic        cnn_error;
  logic        cnn_dbg_valid;
  logic [2:0]  cnn_dbg_tensor;
  logic [15:0] cnn_dbg_index;
  logic signed [31:0] cnn_dbg_value;
  logic signed [31:0] cnn_dbg_fc_bias;

  cnn_top u_cnn (
    .clk        (clk),
    .rst_n      (rst_n),
    .in_we      (cnn_in_we),
    .in_waddr   (cnn_in_waddr),
    .in_wdata   (cnn_in_wdata),
    .start      (cnn_start),
    .busy       (cnn_busy),
    .done       (cnn_done),
    .label      (cnn_label),
    .score0     (cnn_score0),
    .score1     (cnn_score1),
    .error      (cnn_error),
    .dbg_valid  (cnn_dbg_valid),
    .dbg_tensor (cnn_dbg_tensor),
    .dbg_index  (cnn_dbg_index),
    .dbg_value  (cnn_dbg_value),
    .dbg_fc_bias(cnn_dbg_fc_bias)
  );

  logic [25:0] heartbeat;
  always_ff @(posedge clk or negedge rst_n) begin
    if (!rst_n) heartbeat <= 26'd0;
    else        heartbeat <= heartbeat + 1'b1;
  end

  always_ff @(posedge clk or negedge rst_n) begin
    if (!rst_n) begin
      state        <= S_IDLE;
      word_reg     <= 32'd0;
      debug_first  <= 32'd0;
      debug_last   <= 32'd0;
      debug_gap0   <= 32'sd0;
      debug_bias0  <= 32'sd0;
      word_idx     <= 8'd0;
      byte_idx     <= 2'd0;
      led_reg      <= 4'd0;
      bram_en      <= 1'b1;
      bram_we      <= 4'b0000;
      bram_addr    <= A_CTRL;
      bram_din     <= 32'd0;
      cnn_in_we    <= 1'b0;
      cnn_in_waddr <= 10'd0;
      cnn_in_wdata <= 8'd0;
      cnn_start    <= 1'b0;
    end else begin
      // Defaults (kept unless a state overrides them).
      cnn_start   <= 1'b0;
      cnn_in_we   <= 1'b0;
      bram_en     <= 1'b1;
      bram_we     <= 4'b0000;
      bram_addr   <= bram_addr;
      bram_din    <= 32'd0;

      if (cnn_dbg_valid && cnn_dbg_tensor == 3'd5) begin
        if (cnn_dbg_index == 16'd0) debug_gap0 <= cnn_dbg_value;
        if (cnn_dbg_index == 16'd7) debug_bias0 <= cnn_dbg_fc_bias;
      end

      case (state)
        S_IDLE: begin
          bram_addr <= A_CTRL;
          state <= S_POLL_WAIT;
        end

        S_POLL_WAIT: begin
          state <= S_POLL_CTRL;
        end

        S_POLL_CTRL: begin
          if (bram_dout[0]) begin
            // Clear START.
            bram_we   <= 4'b1111;
            bram_addr <= A_CTRL;
            bram_din  <= 32'd0;
            word_idx  <= 8'd0;
            byte_idx  <= 2'd0;
            state     <= S_CLR_CTRL;
          end
        end

        S_CLR_CTRL: begin
          bram_we   <= 4'b1111;
          bram_addr <= A_STATUS;
          bram_din  <= 32'h2; // BUSY
          state     <= S_SET_BUSY;
        end

        S_SET_BUSY: begin
          bram_addr <= A_TENSOR_BASE + {22'd0, word_idx, 2'b00};
          state     <= S_READ_WORD;
        end

        S_READ_WORD: begin
          // Hold addrb for the BRAM read latency.
          bram_addr <= A_TENSOR_BASE + {22'd0, word_idx, 2'b00};
          state     <= S_READ_HOLD;
        end

        S_READ_HOLD: begin
          bram_addr <= A_TENSOR_BASE + {22'd0, word_idx, 2'b00};
          state     <= S_READ_LATCH;
        end

        S_READ_LATCH: begin
          word_reg <= bram_dout;
          if (word_idx == 8'd0)   debug_first <= bram_dout;
          if (word_idx == 8'd255) debug_last  <= bram_dout;
          byte_idx <= 2'd0;
          state    <= S_WRITE_BYTES;
        end

        S_WRITE_BYTES: begin
          cnn_in_we    <= 1'b1;
          cnn_in_waddr <= {word_idx, byte_idx}; // word_idx*4 + byte_idx
          cnn_in_wdata <= word_reg[(8 * byte_idx) +: 8];
          if (byte_idx == 2'd3) begin
            if (word_idx == 8'd255) begin
              state <= S_START_CNN;
            end else begin
              word_idx <= word_idx + 8'd1;
              state    <= S_READ_WORD;
            end
          end else begin
            byte_idx <= byte_idx + 2'd1;
          end
        end

        S_START_CNN: begin
          cnn_start <= 1'b1;
          state     <= S_WAIT_CNN;
        end

        S_WAIT_CNN: begin
          if (cnn_done) begin
            bram_we   <= 4'b1111;
            bram_addr <= A_LABEL;
            bram_din  <= {24'd0, cnn_label};
            state     <= S_STORE_LABEL;
          end
        end

        S_STORE_LABEL: begin
          bram_we   <= 4'b1111;
          bram_addr <= A_SCORE0;
          bram_din  <= cnn_score0;
          state     <= S_STORE_SCORE0;
        end

        S_STORE_SCORE0: begin
          bram_we   <= 4'b1111;
          bram_addr <= A_SCORE1;
          bram_din  <= cnn_score1;
          state     <= S_STORE_SCORE1;
        end

        S_STORE_SCORE1: begin
          bram_we   <= 4'b1111;
          bram_addr <= A_DEBUG_FIRST;
          bram_din  <= debug_first;
          state     <= S_STORE_DEBUG_FIRST;
        end

        S_STORE_DEBUG_FIRST: begin
          bram_we   <= 4'b1111;
          bram_addr <= A_DEBUG_LAST;
          bram_din  <= debug_last;
          state     <= S_STORE_DEBUG_LAST;
        end

        S_STORE_DEBUG_LAST: begin
          bram_we   <= 4'b1111;
          bram_addr <= A_DEBUG_GAP0;
          bram_din  <= debug_gap0;
          state     <= S_STORE_DEBUG_GAP0;
        end

        S_STORE_DEBUG_GAP0: begin
          bram_we   <= 4'b1111;
          bram_addr <= A_DEBUG_BIAS0;
          bram_din  <= debug_bias0;
          state     <= S_STORE_DEBUG_BIAS0;
        end

        S_STORE_DEBUG_BIAS0: begin
          bram_we   <= 4'b1111;
          bram_addr <= A_STATUS;
          bram_din  <= 32'h1; // DONE, not busy
          state     <= S_STORE_STATUS;
        end

        S_STORE_STATUS: begin
          state <= S_IDLE;
        end

        default: state <= S_IDLE;
      endcase

      led_reg <= {cnn_error, (state == S_IDLE || state == S_POLL_WAIT || state == S_POLL_CTRL) ? 1'b0 : 1'b1, heartbeat[25], cnn_label[0]};
    end
  end

  assign led = led_reg;

endmodule
