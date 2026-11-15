module packet_parser #(
  parameter int CLKS_PER_BIT = 434
) (
  input  logic        clk,
  input  logic        rst_n,
  input  logic        rx_valid,
  input  logic [7:0]  rx_data,
  input  logic        allow_write,
  output logic        ram_we,
  output logic [9:0]  ram_addr,
  output logic [7:0]  ram_data,
  output logic        packet_done,
  output logic [7:0]  packet_frame_id,
  output logic [7:0]  packet_status
);

  localparam logic [7:0] STATUS_OK = 8'h00;
  localparam logic [7:0] STATUS_CHECKSUM = 8'h01;
  localparam logic [7:0] STATUS_LENGTH = 8'h02;

  typedef enum logic [2:0] {
    S_A5,
    S_5A,
    S_TYPE,
    S_ID,
    S_LENH,
    S_LENL,
    S_DATA,
    S_SUM
  } state_t;

  state_t state;
  logic [7:0] sum;
  logic [7:0] frame_id;
  logic [7:0] len_high;
  logic [15:0] length;
  logic [15:0] index;
  logic [15:0] idle_count;
  localparam int IDLE_TIMEOUT = 20 * CLKS_PER_BIT;

  always_ff @(posedge clk or negedge rst_n) begin
    if (!rst_n) begin
      state <= S_A5;
      sum <= 8'd0;
      frame_id <= 8'd0;
      len_high <= 8'd0;
      length <= 16'd0;
      index <= 16'd0;
      idle_count <= 16'd0;
      ram_we <= 1'b0;
      ram_addr <= 10'd0;
      ram_data <= 8'd0;
      packet_done <= 1'b0;
      packet_frame_id <= 8'd0;
      packet_status <= STATUS_OK;
    end else begin
      ram_we <= 1'b0;
      packet_done <= 1'b0;
      if (rx_valid) begin
        idle_count <= 16'd0;
        case (state)
          S_A5: begin
            if (rx_data == 8'hA5) begin
              state <= S_5A;
            end
          end
          S_5A: begin
            if (rx_data == 8'h5A) begin
              state <= S_TYPE;
            end else if (rx_data != 8'hA5) begin
              state <= S_A5;
            end
          end
          S_TYPE: begin
            if (rx_data == 8'h01) begin
              sum <= rx_data;
              state <= S_ID;
            end else begin
              state <= S_A5;
            end
          end
          S_ID: begin
            frame_id <= rx_data;
            packet_frame_id <= rx_data;
            sum <= sum + rx_data;
            state <= S_LENH;
          end
          S_LENH: begin
            len_high <= rx_data;
            sum <= sum + rx_data;
            state <= S_LENL;
          end
          S_LENL: begin
            length <= {len_high, rx_data};
            sum <= sum + rx_data;
            index <= 16'd0;
            if ({len_high, rx_data} == 16'd0) begin
              state <= S_SUM;
            end else begin
              state <= S_DATA;
            end
          end
          S_DATA: begin
            if (allow_write && index < 16'd1024) begin
              ram_we <= 1'b1;
              ram_addr <= index[9:0];
              ram_data <= rx_data;
            end
            sum <= sum + rx_data;
            index <= index + 16'd1;
            if (index + 16'd1 == length) begin
              state <= S_SUM;
            end
          end
          S_SUM: begin
            packet_done <= 1'b1;
            if (length != 16'd1024) begin
              packet_status <= STATUS_LENGTH;
            end else if (rx_data != sum) begin
              packet_status <= STATUS_CHECKSUM;
            end else begin
              packet_status <= STATUS_OK;
            end
            state <= S_A5;
          end
          default: state <= S_A5;
        endcase
      end else begin
        if (idle_count < IDLE_TIMEOUT) begin
          idle_count <= idle_count + 16'd1;
        end else if (state != S_A5) begin
          state <= S_A5;
          index <= 16'd0;
          idle_count <= 16'd0;
        end
      end
    end
  end

endmodule
