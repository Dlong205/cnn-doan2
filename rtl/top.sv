module top #(
  parameter int CLKS_PER_BIT = 434
) (
  input  logic               clk,
  input  logic               rst_n,
  input  logic               uart_rx,
  output logic               uart_tx,
  output logic [1:0]         led,
  output logic               dbg_valid,
  output logic [2:0]         dbg_tensor,
  output logic [15:0]        dbg_index,
  output logic signed [31:0] dbg_value
);

  localparam logic [7:0] STATUS_OK = 8'h00;
  localparam logic [7:0] STATUS_BUSY = 8'h03;

  logic rx_valid;
  logic [7:0] rx_data;
  logic rx_frame_error;

  logic parser_ram_we;
  logic [9:0] parser_ram_addr;
  logic [7:0] parser_ram_data;
  logic packet_done;
  logic [7:0] packet_frame_id;
  logic [7:0] packet_status;

  logic cnn_busy;
  logic cnn_done;
  logic [7:0] cnn_label;
  logic signed [31:0] cnn_score0;
  logic signed [31:0] cnn_score1;
  logic cnn_error;
  logic cnn_start;

  logic tx_start;
  logic [7:0] tx_data;
  logic tx_busy;

  typedef enum logic {
    MAIN_IDLE,
    MAIN_WAIT
  } main_state_t;

  main_state_t main_state;
  logic [7:0] active_frame_id;
  logic reply_req;
  logic [7:0] reply_frame_id;
  logic [7:0] reply_label;
  logic [7:0] reply_status;

  typedef enum logic [1:0] {
    REPLY_IDLE,
    REPLY_LOAD,
    REPLY_SEND
  } reply_state_t;

  reply_state_t reply_state;
  logic [31:0] reply_shift;
  logic [1:0] reply_count;

  uart_rx #(.CLKS_PER_BIT(CLKS_PER_BIT)) u_uart_rx (
    .clk         (clk),
    .rst_n       (rst_n),
    .rx          (uart_rx),
    .valid       (rx_valid),
    .data        (rx_data),
    .frame_error (rx_frame_error)
  );

  packet_parser #(.CLKS_PER_BIT(CLKS_PER_BIT)) u_parser (
    .clk             (clk),
    .rst_n           (rst_n),
    .rx_valid        (rx_valid),
    .rx_data         (rx_data),
    .allow_write     (!cnn_busy),
    .ram_we          (parser_ram_we),
    .ram_addr        (parser_ram_addr),
    .ram_data        (parser_ram_data),
    .packet_done     (packet_done),
    .packet_frame_id (packet_frame_id),
    .packet_status   (packet_status)
  );

  cnn_top u_cnn (
    .clk        (clk),
    .rst_n      (rst_n),
    .in_we      (parser_ram_we),
    .in_waddr   (parser_ram_addr),
    .in_wdata   (parser_ram_data),
    .start      (cnn_start),
    .busy       (cnn_busy),
    .done       (cnn_done),
    .label      (cnn_label),
    .score0     (cnn_score0),
    .score1     (cnn_score1),
    .error      (cnn_error),
    .dbg_valid  (dbg_valid),
    .dbg_tensor (dbg_tensor),
    .dbg_index  (dbg_index),
    .dbg_value  (dbg_value),
    .dbg_fc_bias()
  );

  uart_tx #(.CLKS_PER_BIT(CLKS_PER_BIT)) u_uart_tx (
    .clk   (clk),
    .rst_n (rst_n),
    .start (tx_start),
    .data  (tx_data),
    .tx    (uart_tx),
    .busy  (tx_busy)
  );

  assign led = {cnn_busy, cnn_label[0]};

  always_ff @(posedge clk or negedge rst_n) begin
    if (!rst_n) begin
      main_state <= MAIN_IDLE;
      active_frame_id <= 8'd0;
      cnn_start <= 1'b0;
      reply_req <= 1'b0;
      reply_frame_id <= 8'd0;
      reply_label <= 8'd0;
      reply_status <= STATUS_OK;
    end else begin
      cnn_start <= 1'b0;
      reply_req <= 1'b0;
      case (main_state)
        MAIN_IDLE: begin
          if (packet_done) begin
            if (packet_status != STATUS_OK) begin
              reply_req <= 1'b1;
              reply_frame_id <= packet_frame_id;
              reply_label <= 8'd0;
              reply_status <= packet_status;
            end else if (cnn_busy) begin
              reply_req <= 1'b1;
              reply_frame_id <= packet_frame_id;
              reply_label <= 8'd0;
              reply_status <= STATUS_BUSY;
            end else begin
              active_frame_id <= packet_frame_id;
              cnn_start <= 1'b1;
              main_state <= MAIN_WAIT;
            end
          end
        end
        MAIN_WAIT: begin
          if (cnn_done) begin
            reply_req <= 1'b1;
            reply_frame_id <= active_frame_id;
            reply_label <= cnn_label;
            reply_status <= STATUS_OK;
            main_state <= MAIN_IDLE;
          end else if (packet_done) begin
            reply_req <= 1'b1;
            reply_frame_id <= packet_frame_id;
            reply_label <= 8'd0;
            reply_status <= STATUS_BUSY;
          end
        end
        default: main_state <= MAIN_IDLE;
      endcase
    end
  end

  always_ff @(posedge clk or negedge rst_n) begin
    if (!rst_n) begin
      reply_state <= REPLY_IDLE;
      reply_shift <= 32'd0;
      reply_count <= 2'd0;
      tx_start <= 1'b0;
      tx_data <= 8'd0;
    end else begin
      tx_start <= 1'b0;
      case (reply_state)
        REPLY_IDLE: begin
          if (reply_req) begin
            reply_shift <= {8'h5A, reply_frame_id, reply_label, reply_status};
            reply_count <= 2'd0;
            tx_data <= 8'h5A;
            tx_start <= 1'b1;
            reply_state <= REPLY_LOAD;
          end
        end
        REPLY_LOAD: begin
          if (tx_busy) begin
            reply_state <= REPLY_SEND;
          end
        end
        REPLY_SEND: begin
          if (!tx_busy) begin
            if (reply_count == 2'd3) begin
              reply_state <= REPLY_IDLE;
            end else begin
              reply_count <= reply_count + 2'd1;
              reply_shift <= {reply_shift[23:0], 8'd0};
              tx_data <= reply_shift[23:16];
              tx_start <= 1'b1;
              reply_state <= REPLY_LOAD;
            end
          end
        end
        default: reply_state <= REPLY_IDLE;
      endcase
    end
  end

endmodule
