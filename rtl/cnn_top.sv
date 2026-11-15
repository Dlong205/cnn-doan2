module cnn_top (
  input  logic               clk,
  input  logic               rst_n,
  input  logic               in_we,
  input  logic [9:0]         in_waddr,
  input  logic [7:0]         in_wdata,
  input  logic               start,
  output logic               busy,
  output logic               done,
  output logic [7:0]         label,
  output logic signed [31:0] score0,
  output logic signed [31:0] score1,
  output logic               error,
  output logic               dbg_valid,
  output logic [2:0]         dbg_tensor,
  output logic [15:0]        dbg_index,
  output logic signed [31:0] dbg_value,
  output logic signed [31:0] dbg_fc_bias
);

  logic [7:0] input_rdata;

  logic signed [7:0] feat1_rdata;
  logic signed [7:0] feat2_rdata;
  logic signed [7:0] feat3_rdata;
  logic signed [7:0] feat4_rdata;
  logic signed [7:0] gap_rdata;

  logic feat1_we;
  logic feat2_we;
  logic feat3_we;
  logic feat4_we;
  logic gap_we;

  logic [11:0] feat1_waddr;
  logic [9:0]  feat2_waddr;
  logic [11:0] feat3_waddr;
  logic [8:0]  feat4_waddr;
  logic [2:0]  gap_waddr;

  logic signed [7:0] feat1_wdata;
  logic signed [7:0] feat2_wdata;
  logic signed [7:0] feat3_wdata;
  logic signed [7:0] feat4_wdata;
  logic signed [7:0] gap_wdata;

  logic [11:0] feat1_raddr;
  logic [9:0]  feat2_raddr;
  logic [11:0] feat3_raddr;
  logic [8:0]  feat4_raddr;

  logic [11:0] conv_rd_addr;
  logic        conv_rd_sel;
  logic signed [8:0] conv_rd_data;
  logic [8:0]  conv_w_addr;
  logic signed [7:0] conv_w_data;
  logic [3:0]  conv_b_addr;
  logic signed [31:0] conv_b_data;
  logic        conv_wr_en;
  logic [11:0] conv_wr_addr;
  logic signed [7:0] conv_wr_data;
  logic        conv_wr_sel;
  logic        conv_busy;
  logic        conv_done;
  logic        conv_start;
  logic        conv_layer;
  logic        conv_dbg_valid;
  logic [2:0]  conv_dbg_tensor;
  logic [15:0] conv_dbg_index;
  logic signed [31:0] conv_dbg_value;

  logic [11:0] pool_rd_addr;
  logic        pool_rd_sel;
  logic signed [7:0] pool_rd_data;
  logic        pool_wr_en;
  logic [11:0] pool_wr_addr;
  logic signed [7:0] pool_wr_data;
  logic        pool_wr_sel;
  logic        pool_busy;
  logic        pool_done;
  logic        pool_start;
  logic        pool_layer;
  logic        pool_dbg_valid;
  logic [2:0]  pool_dbg_tensor;
  logic [15:0] pool_dbg_index;
  logic signed [31:0] pool_dbg_value;

  logic [8:0]  gapfc_pool_addr;
  logic signed [7:0] gapfc_pool_data;
  logic [2:0]  gapfc_gap_raddr;
  logic [3:0]  gapfc_fc_w_addr;
  logic signed [7:0] gapfc_fc_w_data;
  logic [1:0]  gapfc_fc_b_addr;
  logic signed [31:0] gapfc_fc_b_data;
  logic signed [31:0] gapfc_score0;
  logic signed [31:0] gapfc_score1;
  logic        gapfc_label;
  logic        gapfc_busy;
  logic        gapfc_done;
  logic        gapfc_start;
  logic        gapfc_dbg_valid;
  logic [2:0]  gapfc_dbg_tensor;
  logic [15:0] gapfc_dbg_index;
  logic signed [31:0] gapfc_dbg_value;

  typedef enum logic [2:0] {
    CTRL_IDLE,
    CTRL_CONV1,
    CTRL_POOL1,
    CTRL_CONV2,
    CTRL_POOL2,
    CTRL_GAPFC,
    CTRL_DONE
  } ctrl_state_t;

  ctrl_state_t ctrl_state;

  input_ram u_input_ram (
    .clk   (clk),
    .we    (in_we),
    .waddr (in_waddr),
    .wdata (in_wdata),
    .raddr (conv_rd_addr[9:0]),
    .rdata (input_rdata)
  );

  feat_ram #(.DEPTH(3600), .ADDR_W(12)) u_feat1 (
    .clk   (clk),
    .we    (feat1_we),
    .waddr (feat1_waddr),
    .wdata (feat1_wdata),
    .raddr (feat1_raddr),
    .rdata (feat1_rdata)
  );

  feat_ram #(.DEPTH(900), .ADDR_W(10)) u_feat2 (
    .clk   (clk),
    .we    (feat2_we),
    .waddr (feat2_waddr),
    .wdata (feat2_wdata),
    .raddr (feat2_raddr),
    .rdata (feat2_rdata)
  );

  feat_ram #(.DEPTH(1352), .ADDR_W(11)) u_feat3 (
    .clk   (clk),
    .we    (feat3_we),
    .waddr (feat3_waddr),
    .wdata (feat3_wdata),
    .raddr (feat3_raddr),
    .rdata (feat3_rdata)
  );

  feat_ram #(.DEPTH(288), .ADDR_W(9)) u_feat4 (
    .clk   (clk),
    .we    (feat4_we),
    .waddr (feat4_waddr),
    .wdata (feat4_wdata),
    .raddr (feat4_raddr),
    .rdata (feat4_rdata)
  );

  feat_ram #(.DEPTH(8), .ADDR_W(3)) u_gap (
    .clk   (clk),
    .we    (gap_we),
    .waddr (gap_waddr),
    .wdata (gap_wdata),
    .raddr (gapfc_gap_raddr),
    .rdata (gap_rdata)
  );

  weight_rom u_weight_rom (
    .clk         (clk),
    .conv_w_addr (conv_w_addr),
    .conv_w_data (conv_w_data),
    .conv_b_addr (conv_b_addr),
    .conv_b_data (conv_b_data),
    .fc_w_addr   (gapfc_fc_w_addr),
    .fc_w_data   (gapfc_fc_w_data),
    .fc_b_addr   (gapfc_fc_b_addr),
    .fc_b_data   (gapfc_fc_b_data)
  );

  always_comb begin
    if (conv_rd_sel) begin
      conv_rd_data = {feat2_rdata[7], feat2_rdata};
    end else begin
      conv_rd_data = {1'b0, input_rdata};
    end
  end

  always_comb begin
    pool_rd_data = pool_rd_sel ? feat3_rdata : feat1_rdata;
  end

  assign feat1_we    = conv_wr_en && !conv_wr_sel;
  assign feat1_waddr = conv_wr_addr;
  assign feat1_wdata = conv_wr_data;
  assign feat1_raddr = pool_rd_addr;

  assign feat2_we    = pool_wr_en && !pool_wr_sel;
  assign feat2_waddr = pool_wr_addr[9:0];
  assign feat2_wdata = pool_wr_data;
  assign feat2_raddr = conv_rd_addr[9:0];

  assign feat3_we    = conv_wr_en && conv_wr_sel;
  assign feat3_waddr = conv_wr_addr[10:0];
  assign feat3_wdata = conv_wr_data;
  assign feat3_raddr = pool_rd_addr;

  assign feat4_we    = pool_wr_en && pool_wr_sel;
  assign feat4_waddr = pool_wr_addr[8:0];
  assign feat4_wdata = pool_wr_data;
  assign feat4_raddr = gapfc_pool_addr;

  conv_engine u_conv (
    .clk        (clk),
    .rst_n      (rst_n),
    .start      (conv_start),
    .layer      (conv_layer),
    .busy       (conv_busy),
    .done       (conv_done),
    .rd_addr    (conv_rd_addr),
    .rd_sel     (conv_rd_sel),
    .rd_data    (conv_rd_data),
    .w_addr     (conv_w_addr),
    .w_data     (conv_w_data),
    .b_addr     (conv_b_addr),
    .b_data     (conv_b_data),
    .wr_en      (conv_wr_en),
    .wr_addr    (conv_wr_addr),
    .wr_data    (conv_wr_data),
    .wr_sel     (conv_wr_sel),
    .dbg_valid  (conv_dbg_valid),
    .dbg_tensor (conv_dbg_tensor),
    .dbg_index  (conv_dbg_index),
    .dbg_value  (conv_dbg_value)
  );

  pool_engine u_pool (
    .clk        (clk),
    .rst_n      (rst_n),
    .start      (pool_start),
    .layer      (pool_layer),
    .busy       (pool_busy),
    .done       (pool_done),
    .rd_addr    (pool_rd_addr),
    .rd_sel     (pool_rd_sel),
    .rd_data    (pool_rd_data),
    .wr_en      (pool_wr_en),
    .wr_addr    (pool_wr_addr),
    .wr_data    (pool_wr_data),
    .wr_sel     (pool_wr_sel),
    .dbg_valid  (pool_dbg_valid),
    .dbg_tensor (pool_dbg_tensor),
    .dbg_index  (pool_dbg_index),
    .dbg_value  (pool_dbg_value)
  );

  gap_fc u_gap_fc (
    .clk        (clk),
    .rst_n      (rst_n),
    .start      (gapfc_start),
    .busy       (gapfc_busy),
    .done       (gapfc_done),
    .pool_addr  (gapfc_pool_addr),
    .pool_data  (feat4_rdata),
    .gap_we     (gap_we),
    .gap_waddr  (gap_waddr),
    .gap_wdata  (gap_wdata),
    .gap_raddr  (gapfc_gap_raddr),
    .gap_rdata  (gap_rdata),
    .fc_w_addr  (gapfc_fc_w_addr),
    .fc_w_data  (gapfc_fc_w_data),
    .fc_b_addr  (gapfc_fc_b_addr),
    .fc_b_data  (gapfc_fc_b_data),
    .score0     (gapfc_score0),
    .score1     (gapfc_score1),
    .label      (gapfc_label),
    .dbg_valid  (gapfc_dbg_valid),
    .dbg_tensor (gapfc_dbg_tensor),
    .dbg_index  (gapfc_dbg_index),
    .dbg_value  (gapfc_dbg_value)
  );

  always_comb begin
    dbg_valid  = 1'b0;
    dbg_tensor = 3'd0;
    dbg_index  = 16'd0;
    dbg_value  = 32'sd0;
    if (conv_dbg_valid) begin
      dbg_valid  = 1'b1;
      dbg_tensor = conv_dbg_tensor;
      dbg_index  = conv_dbg_index;
      dbg_value  = conv_dbg_value;
    end else if (pool_dbg_valid) begin
      dbg_valid  = 1'b1;
      dbg_tensor = pool_dbg_tensor;
      dbg_index  = pool_dbg_index;
      dbg_value  = pool_dbg_value;
    end else if (gapfc_dbg_valid) begin
      dbg_valid  = 1'b1;
      dbg_tensor = gapfc_dbg_tensor;
      dbg_index  = gapfc_dbg_index;
      dbg_value  = gapfc_dbg_value;
    end
  end

  assign busy   = (ctrl_state != CTRL_IDLE) || conv_busy || pool_busy || gapfc_busy;
  assign done   = (ctrl_state == CTRL_DONE);
  assign label  = gapfc_label ? 8'd1 : 8'd0;
  assign score0 = gapfc_score0;
  assign score1 = gapfc_score1;
  assign dbg_fc_bias = gapfc_fc_b_data;
  assign error  = 1'b0;

  always_ff @(posedge clk or negedge rst_n) begin
    if (!rst_n) begin
      ctrl_state <= CTRL_IDLE;
      conv_start <= 1'b0;
      conv_layer <= 1'b0;
      pool_start <= 1'b0;
      pool_layer <= 1'b0;
      gapfc_start <= 1'b0;
    end else begin
      case (ctrl_state)
        CTRL_IDLE: begin
          conv_start <= 1'b0;
          pool_start <= 1'b0;
          gapfc_start <= 1'b0;
          if (start && !busy) begin
            conv_layer <= 1'b0;
            conv_start <= 1'b1;
            ctrl_state <= CTRL_CONV1;
          end
        end
        CTRL_CONV1: begin
          conv_start <= 1'b0;
          if (conv_done) begin
            pool_layer <= 1'b0;
            pool_start <= 1'b1;
            ctrl_state <= CTRL_POOL1;
          end
        end
        CTRL_POOL1: begin
          pool_start <= 1'b0;
          if (pool_done) begin
            conv_layer <= 1'b1;
            conv_start <= 1'b1;
            ctrl_state <= CTRL_CONV2;
          end
        end
        CTRL_CONV2: begin
          conv_start <= 1'b0;
          if (conv_done) begin
            pool_layer <= 1'b1;
            pool_start <= 1'b1;
            ctrl_state <= CTRL_POOL2;
          end
        end
        CTRL_POOL2: begin
          pool_start <= 1'b0;
          if (pool_done) begin
            gapfc_start <= 1'b1;
            ctrl_state <= CTRL_GAPFC;
          end
        end
        CTRL_GAPFC: begin
          gapfc_start <= 1'b0;
          if (gapfc_done) begin
            ctrl_state <= CTRL_DONE;
          end
        end
        CTRL_DONE: begin
          ctrl_state <= CTRL_IDLE;
        end
        default: ctrl_state <= CTRL_IDLE;
      endcase
    end
  end

endmodule
