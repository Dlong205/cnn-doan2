import cnn_params_pkg::*;
import cnn_math_pkg::*;

module conv_engine (
  input  logic               clk,
  input  logic               rst_n,
  input  logic               start,
  input  logic               layer,
  output logic               busy,
  output logic               done,
  output logic [11:0]        rd_addr,
  output logic               rd_sel,
  input  logic signed [8:0]  rd_data,
  output logic [8:0]         w_addr,
  input  logic signed [7:0]  w_data,
  output logic [3:0]         b_addr,
  input  logic signed [31:0] b_data,
  output logic               wr_en,
  output logic [11:0]        wr_addr,
  output logic signed [7:0]  wr_data,
  output logic               wr_sel,
  output logic               dbg_valid,
  output logic [2:0]         dbg_tensor,
  output logic [15:0]        dbg_index,
  output logic signed [31:0] dbg_value
);

  typedef enum logic [2:0] {
    IDLE,
    READ,
    MAC,
    WRITE,
    DONE
  } state_t;

  state_t state;
  logic layer_q;
  logic [3:0] oc;
  logic [4:0] oy;
  logic [4:0] ox;
  logic [2:0] ic;
  logic [1:0] ky;
  logic [1:0] kx;

  logic signed [31:0] acc;
  logic signed [31:0] mult;
  int unsigned shift;
  logic signed [7:0] q_out;

  logic [3:0] in_ch;
  logic [3:0] out_ch;
  logic [4:0] out_dim;
  logic [8:0] w_offset;
  logic [3:0] b_offset;

  logic [11:0] rd_addr_c;
  logic [11:0] wr_addr_c;
  logic [8:0] w_addr_c;
  logic [3:0] b_addr_c;
  logic last_product;
  logic last_output;

  assign in_ch   = layer_q ? 4'd4  : 4'd1;
  assign out_ch  = layer_q ? 4'd8  : 4'd4;
  assign out_dim = layer_q ? 5'd13 : 5'd30;
  assign w_offset = layer_q ? 9'd36 : 9'd0;
  assign b_offset = layer_q ? 4'd4  : 4'd0;

  always_comb begin
    int unsigned idx;
    if (layer_q) begin
      idx = ic * 225 + (oy + ky) * 15 + (ox + kx);
    end else begin
      idx = (oy + ky) * 32 + (ox + kx);
    end
    rd_addr_c = idx[11:0];
    idx = w_offset + ((oc * in_ch + ic) * 3 + ky) * 3 + kx;
    w_addr_c = idx[8:0];
    b_addr_c = b_offset + oc;
    idx = (oc * out_dim + oy) * out_dim + ox;
    wr_addr_c = idx[11:0];
  end

  assign last_product = (ic == in_ch - 1) && (ky == 2'd2) && (kx == 2'd2);
  assign last_output = (oc == out_ch - 1) && (oy == out_dim - 1) && (ox == out_dim - 1);

  always_comb begin
    if (layer_q) begin
      mult  = CONV2_M;
      shift = CONV2_S;
    end else begin
      mult  = CONV1_M;
      shift = CONV1_S;
    end
  end

  assign q_out = relu_requant(acc, mult, shift);

  assign rd_addr = rd_addr_c;
  assign rd_sel  = layer_q;
  assign w_addr  = w_addr_c;
  assign b_addr  = b_addr_c;
  assign wr_en   = (state == WRITE);
  assign wr_addr = wr_addr_c;
  assign wr_data = q_out;
  assign wr_sel  = layer_q;
  assign dbg_valid  = (state == WRITE);
  assign dbg_tensor = layer_q ? 3'd3 : 3'd1;
  assign dbg_index  = {4'b0, wr_addr_c};
  assign dbg_value  = {{24{q_out[7]}}, q_out};

  always_ff @(posedge clk or negedge rst_n) begin
    if (!rst_n) begin
      state <= IDLE;
      layer_q <= 1'b0;
      oc <= 4'd0;
      oy <= 5'd0;
      ox <= 5'd0;
      ic <= 3'd0;
      ky <= 2'd0;
      kx <= 2'd0;
    end else begin
      case (state)
        IDLE: begin
          if (start) begin
            layer_q <= layer;
            oc <= 4'd0;
            oy <= 5'd0;
            ox <= 5'd0;
            ic <= 3'd0;
            ky <= 2'd0;
            kx <= 2'd0;
            state <= READ;
          end
        end
        READ: begin
          state <= MAC;
        end
        MAC: begin
          if (last_product) begin
            state <= WRITE;
          end else begin
            state <= READ;
            if (kx != 2'd2) begin
              kx <= kx + 2'd1;
            end else begin
              kx <= 2'd0;
              if (ky != 2'd2) begin
                ky <= ky + 2'd1;
              end else begin
                ky <= 2'd0;
                ic <= ic + 3'd1;
              end
            end
          end
        end
        WRITE: begin
          if (last_output) begin
            state <= DONE;
          end else begin
            ic <= 3'd0;
            ky <= 2'd0;
            kx <= 2'd0;
            if (ox != out_dim - 1) begin
              ox <= ox + 5'd1;
            end else begin
              ox <= 5'd0;
              if (oy != out_dim - 1) begin
                oy <= oy + 5'd1;
              end else begin
                oy <= 5'd0;
                oc <= oc + 4'd1;
              end
            end
            state <= READ;
          end
        end
        DONE: begin
          state <= IDLE;
        end
        default: state <= IDLE;
      endcase
    end
  end

  assign busy = (state != IDLE) && (state != DONE);
  assign done = (state == DONE);

  mac_unit u_mac (
    .clk    (clk),
    .rst_n  (rst_n),
    .clear  (1'b0),
    .load   ((state == MAC) && (ic == 3'd0) && (ky == 2'd0) && (kx == 2'd0)),
    .enable (state == MAC),
    .bias   (b_data),
    .a      (rd_data),
    .b      (w_data),
    .acc    (acc)
  );

endmodule
