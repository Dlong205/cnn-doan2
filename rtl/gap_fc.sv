import cnn_params_pkg::*;
import cnn_math_pkg::*;

module gap_fc (
  input  logic               clk,
  input  logic               rst_n,
  input  logic               start,
  output logic               busy,
  output logic               done,
  output logic [8:0]         pool_addr,
  input  logic signed [7:0]  pool_data,
  output logic               gap_we,
  output logic [2:0]         gap_waddr,
  output logic signed [7:0]  gap_wdata,
  output logic [2:0]         gap_raddr,
  input  logic signed [7:0]  gap_rdata,
  output logic [3:0]         fc_w_addr,
  input  logic signed [7:0]  fc_w_data,
  output logic [1:0]         fc_b_addr,
  input  logic signed [31:0] fc_b_data,
  output logic signed [31:0] score0,
  output logic signed [31:0] score1,
  output logic               label,
  output logic               dbg_valid,
  output logic [2:0]         dbg_tensor,
  output logic [15:0]        dbg_index,
  output logic signed [31:0] dbg_value
);

  typedef enum logic [2:0] {
    IDLE,
    GAP_READ,
    GAP_ACC,
    GAP_WRITE,
    FC_READ,
    FC_MAC,
    FC_SCORE,
    DONE
  } state_t;

  state_t state;
  logic [2:0] ch;
  logic [5:0] i;
  logic cl;
  logic [3:0] fi;
  logic signed [31:0] sum;
  logic signed [31:0] acc;
  logic signed [31:0] score0_r;
  logic signed [31:0] score1_r;
  logic signed [31:0] gap_value;
  logic signed [7:0] gap_q;

  assign gap_value = requant(sum, GAP_M, GAP_S);
  assign gap_q = gap_value[7:0];
  always_comb begin
    int unsigned idx;
    idx = ch * 36 + i;
    pool_addr = idx[8:0];
  end
  assign gap_we = (state == GAP_WRITE);
  assign gap_waddr = ch;
  assign gap_wdata = gap_q;
  assign gap_raddr = fi[2:0];
  assign fc_w_addr = (cl * 4'd8) + fi;
  assign fc_b_addr = {1'b0, cl};
  assign score0 = score0_r;
  assign score1 = score1_r;
  assign label = (score1_r > score0_r);
  assign dbg_valid = (state == GAP_WRITE);
  assign dbg_tensor = 3'd5;
  assign dbg_index = {13'b0, ch};
  assign dbg_value = {{24{gap_q[7]}}, gap_q};
  assign busy = (state != IDLE) && (state != DONE);
  assign done = (state == DONE);

  always_ff @(posedge clk or negedge rst_n) begin
    if (!rst_n) begin
      state <= IDLE;
      ch <= 3'd0;
      i <= 6'd0;
      cl <= 1'b0;
      fi <= 4'd0;
      sum <= 32'sd0;
      score0_r <= 32'sd0;
      score1_r <= 32'sd0;
    end else begin
      case (state)
        IDLE: begin
          if (start) begin
            ch <= 3'd0;
            i <= 6'd0;
            cl <= 1'b0;
            fi <= 4'd0;
            sum <= 32'sd0;
            score0_r <= 32'sd0;
            score1_r <= 32'sd0;
            state <= GAP_READ;
          end
        end
        GAP_READ: begin
          state <= GAP_ACC;
        end
        GAP_ACC: begin
          if (i == 6'd0) begin
            sum <= {{24{pool_data[7]}}, pool_data};
          end else begin
            sum <= sum + {{24{pool_data[7]}}, pool_data};
          end
          if (i == 6'd35) begin
            state <= GAP_WRITE;
          end else begin
            i <= i + 6'd1;
            state <= GAP_READ;
          end
        end
        GAP_WRITE: begin
          i <= 6'd0;
          sum <= 32'sd0;
          if (ch == 3'd7) begin
            ch <= 3'd0;
            state <= FC_READ;
          end else begin
            ch <= ch + 3'd1;
            state <= GAP_READ;
          end
        end
        FC_READ: begin
          state <= FC_MAC;
        end
        FC_MAC: begin
          if (fi == 4'd0) begin
            acc <= fc_b_data + ({{24{gap_rdata[7]}}, gap_rdata} * {{24{fc_w_data[7]}}, fc_w_data});
          end else begin
            acc <= acc + ({{24{gap_rdata[7]}}, gap_rdata} * {{24{fc_w_data[7]}}, fc_w_data});
          end
          if (fi == 4'd7) begin
            state <= FC_SCORE;
          end else begin
            fi <= fi + 4'd1;
            state <= FC_READ;
          end
        end
        FC_SCORE: begin
          if (!cl) begin
            score0_r <= acc;
            cl <= 1'b1;
            fi <= 4'd0;
            state <= FC_READ;
          end else begin
            score1_r <= acc;
            state <= DONE;
          end
        end
        DONE: begin
          state <= IDLE;
        end
        default: state <= IDLE;
      endcase
    end
  end

endmodule
