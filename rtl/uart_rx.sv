module uart_rx #(
  parameter int CLKS_PER_BIT = 434
) (
  input  logic       clk,
  input  logic       rst_n,
  input  logic       rx,
  output logic       valid,
  output logic [7:0] data,
  output logic       frame_error
);

  typedef enum logic [1:0] {
    IDLE,
    START,
    DATA,
    STOP
  } state_t;

  state_t state;
  logic [15:0] count;
  logic [2:0] bit_index;
  logic [7:0] shift;

  always_ff @(posedge clk or negedge rst_n) begin
    if (!rst_n) begin
      state <= IDLE;
      count <= 16'd0;
      bit_index <= 3'd0;
      shift <= 8'd0;
      valid <= 1'b0;
      data <= 8'd0;
      frame_error <= 1'b0;
    end else begin
      valid <= 1'b0;
      frame_error <= 1'b0;
      case (state)
        IDLE: begin
          count <= 16'd0;
          if (!rx) begin
            state <= START;
          end
        end
        START: begin
          if (count == (CLKS_PER_BIT / 2) - 1) begin
            if (!rx) begin
              count <= 16'd0;
              bit_index <= 3'd0;
              state <= DATA;
            end else begin
              state <= IDLE;
            end
          end else begin
            count <= count + 16'd1;
          end
        end
        DATA: begin
          if (count == CLKS_PER_BIT - 1) begin
            count <= 16'd0;
            shift[bit_index] <= rx;
            if (bit_index == 3'd7) begin
              state <= STOP;
            end else begin
              bit_index <= bit_index + 3'd1;
            end
          end else begin
            count <= count + 16'd1;
          end
        end
        STOP: begin
          if (count == CLKS_PER_BIT - 1) begin
            count <= 16'd0;
            if (rx) begin
              valid <= 1'b1;
              data <= shift;
            end else begin
              frame_error <= 1'b1;
            end
            state <= IDLE;
          end else begin
            count <= count + 16'd1;
          end
        end
        default: state <= IDLE;
      endcase
    end
  end

endmodule
