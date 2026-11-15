module uart_tx #(
  parameter int CLKS_PER_BIT = 434
) (
  input  logic       clk,
  input  logic       rst_n,
  input  logic       start,
  input  logic [7:0] data,
  output logic       tx,
  output logic       busy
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

  assign busy = (state != IDLE);

  always_ff @(posedge clk or negedge rst_n) begin
    if (!rst_n) begin
      state <= IDLE;
      count <= 16'd0;
      bit_index <= 3'd0;
      shift <= 8'd0;
      tx <= 1'b1;
    end else begin
      case (state)
        IDLE: begin
          tx <= 1'b1;
          count <= 16'd0;
          if (start) begin
            shift <= data;
            state <= START;
          end
        end
        START: begin
          tx <= 1'b0;
          if (count == CLKS_PER_BIT - 1) begin
            count <= 16'd0;
            bit_index <= 3'd0;
            state <= DATA;
          end else begin
            count <= count + 16'd1;
          end
        end
        DATA: begin
          tx <= shift[bit_index];
          if (count == CLKS_PER_BIT - 1) begin
            count <= 16'd0;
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
          tx <= 1'b1;
          if (count == CLKS_PER_BIT - 1) begin
            count <= 16'd0;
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
