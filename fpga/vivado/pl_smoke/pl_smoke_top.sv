`ifndef SMOKE_DIR
`define SMOKE_DIR "build/pl_smoke_fixture"
`endif

module pl_smoke_top (
  input  logic       clk,
  input  logic       rst_n,
  output logic [3:0] led
);
  `include "smoke_expected.svh"

  typedef enum logic [2:0] {
    LOAD_PRESENT,
    START_PRESENT,
    WAIT_PRESENT,
    LOAD_MISSING,
    START_MISSING,
    WAIT_MISSING,
    FINISHED
  } state_t;

  (* rom_style = "block" *) logic [7:0] roi_present [0:1023];
  (* rom_style = "block" *) logic [7:0] roi_missing [0:1023];
  initial begin
    $readmemh({`SMOKE_DIR, "/roi_present.hex"}, roi_present);
    $readmemh({`SMOKE_DIR, "/roi_missing.hex"}, roi_missing);
  end

  logic [5:0] startup = 6'd0;
  logic [25:0] heartbeat = 26'd0;
  wire core_rst_n = rst_n && (&startup);
  always_ff @(posedge clk or negedge rst_n) begin
    if (!rst_n) begin
      startup <= 6'd0;
      heartbeat <= 26'd0;
    end else begin
      if (!(&startup)) startup <= startup + 1'b1;
      heartbeat <= heartbeat + 1'b1;
    end
  end

  state_t state;
  logic [9:0] index;
  logic [19:0] timeout_count;
  logic pass_present;
  logic pass_missing;
  logic failed;
  logic cnn_busy;
  logic cnn_done;
  logic [7:0] cnn_label;
  logic signed [31:0] score_present;
  logic signed [31:0] score_missing;
  logic cnn_error;

  wire loading = (state == LOAD_PRESENT) || (state == LOAD_MISSING);
  wire starting = (state == START_PRESENT) || (state == START_MISSING);
  wire [7:0] pixel = (state == LOAD_PRESENT) ? roi_present[index] : roi_missing[index];

  cnn_top u_cnn (
    .clk(clk),
    .rst_n(core_rst_n),
    .in_we(loading),
    .in_waddr(index),
    .in_wdata(pixel),
    .start(starting),
    .busy(cnn_busy),
    .done(cnn_done),
    .label(cnn_label),
    .score0(score_present),
    .score1(score_missing),
    .error(cnn_error),
    .dbg_valid(),
    .dbg_tensor(),
    .dbg_index(),
    .dbg_value()
  );

  always_ff @(posedge clk or negedge core_rst_n) begin
    if (!core_rst_n) begin
      state <= LOAD_PRESENT;
      index <= 10'd0;
      timeout_count <= 20'd0;
      pass_present <= 1'b0;
      pass_missing <= 1'b0;
      failed <= 1'b0;
    end else begin
      case (state)
        LOAD_PRESENT: begin
          if (index == 10'd1023) begin
            index <= 10'd0;
            state <= START_PRESENT;
          end else index <= index + 1'b1;
        end
        START_PRESENT: begin
          timeout_count <= 20'd0;
          state <= WAIT_PRESENT;
        end
        WAIT_PRESENT: begin
          if (cnn_done) begin
            pass_present <= !cnn_error &&
              (cnn_label == EXPECT_PRESENT_LABEL) &&
              (score_present == EXPECT_PRESENT_SCORE_PRESENT) &&
              (score_missing == EXPECT_PRESENT_SCORE_MISSING);
            if (cnn_error ||
                (cnn_label != EXPECT_PRESENT_LABEL) ||
                (score_present != EXPECT_PRESENT_SCORE_PRESENT) ||
                (score_missing != EXPECT_PRESENT_SCORE_MISSING)) failed <= 1'b1;
            state <= LOAD_MISSING;
          end else if (timeout_count == 20'd999999) begin
            failed <= 1'b1;
            state <= FINISHED;
          end else timeout_count <= timeout_count + 1'b1;
        end
        LOAD_MISSING: begin
          if (index == 10'd1023) begin
            index <= 10'd0;
            state <= START_MISSING;
          end else index <= index + 1'b1;
        end
        START_MISSING: begin
          timeout_count <= 20'd0;
          state <= WAIT_MISSING;
        end
        WAIT_MISSING: begin
          if (cnn_done) begin
            pass_missing <= !cnn_error &&
              (cnn_label == EXPECT_MISSING_LABEL) &&
              (score_present == EXPECT_MISSING_SCORE_PRESENT) &&
              (score_missing == EXPECT_MISSING_SCORE_MISSING);
            if (cnn_error ||
                (cnn_label != EXPECT_MISSING_LABEL) ||
                (score_present != EXPECT_MISSING_SCORE_PRESENT) ||
                (score_missing != EXPECT_MISSING_SCORE_MISSING)) failed <= 1'b1;
            state <= FINISHED;
          end else if (timeout_count == 20'd999999) begin
            failed <= 1'b1;
            state <= FINISHED;
          end else timeout_count <= timeout_count + 1'b1;
        end
        FINISHED: begin end
        default: state <= LOAD_PRESENT;
      endcase
    end
  end

  assign led = {failed, pass_missing, pass_present, heartbeat[25]};
endmodule
