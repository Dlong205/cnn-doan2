module pool_engine (
  input  logic               clk,
  input  logic               rst_n,
  input  logic               start,
  input  logic               layer,
  output logic               busy,
  output logic               done,
  output logic [11:0]        rd_addr,
  output logic               rd_sel,
  input  logic signed [7:0]  rd_data,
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
    ACC,
    WRITE,
    DONE
  } state_t;

  state_t state;
  logic layer_q;
  logic [3:0] oc;
  logic [4:0] oy;
  logic [4:0] ox;
  logic dy;
  logic dx;
  logic signed [7:0] max_val;

  logic [4:0] in_dim;
  logic [3:0] channels;
  logic [4:0] out_dim;
  logic [11:0] rd_addr_c;
  logic [11:0] wr_addr_c;
  logic last_sample;
  logic last_output;

  assign in_dim   = layer_q ? 5'd13 : 5'd30;
  assign channels = layer_q ? 4'd8  : 4'd4;
  assign out_dim  = layer_q ? 5'd6  : 5'd15;

  always_comb begin
    int unsigned idx;
    idx = (oc * in_dim + (oy * 2 + dy)) * in_dim + (ox * 2 + dx);
    rd_addr_c = idx[11:0];
    idx = (oc * out_dim + oy) * out_dim + ox;
    wr_addr_c = idx[11:0];
  end
  assign last_sample = dy && dx;
  assign last_output = (oc == channels - 1) && (oy == out_dim - 1) && (ox == out_dim - 1);

  assign rd_addr = rd_addr_c;
  assign rd_sel  = layer_q;
  assign wr_en   = (state == WRITE);
  assign wr_addr = wr_addr_c;
  assign wr_data = max_val;
  assign wr_sel  = layer_q;
  assign dbg_valid  = (state == WRITE);
  assign dbg_tensor = layer_q ? 3'd4 : 3'd2;
  assign dbg_index  = {4'b0, wr_addr_c};
  assign dbg_value  = {{24{max_val[7]}}, max_val};
  assign busy = (state != IDLE) && (state != DONE);
  assign done = (state == DONE);

  always_ff @(posedge clk or negedge rst_n) begin
    if (!rst_n) begin
      state <= IDLE;
      layer_q <= 1'b0;
      oc <= 4'd0;
      oy <= 5'd0;
      ox <= 5'd0;
      dy <= 1'b0;
      dx <= 1'b0;
      max_val <= -8'sd128;
    end else begin
      case (state)
        IDLE: begin
          if (start) begin
            layer_q <= layer;
            oc <= 4'd0;
            oy <= 5'd0;
            ox <= 5'd0;
            dy <= 1'b0;
            dx <= 1'b0;
            max_val <= -8'sd128;
            state <= READ;
          end
        end
        READ: begin
          state <= ACC;
        end
        ACC: begin
          if (rd_data > max_val) begin
            max_val <= rd_data;
          end
          if (last_sample) begin
            state <= WRITE;
          end else begin
            if (!dx) begin
              dx <= 1'b1;
            end else begin
              dx <= 1'b0;
              dy <= 1'b1;
            end
            state <= READ;
          end
        end
        WRITE: begin
          if (last_output) begin
            state <= DONE;
          end else begin
            dy <= 1'b0;
            dx <= 1'b0;
            max_val <= -8'sd128;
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

endmodule
