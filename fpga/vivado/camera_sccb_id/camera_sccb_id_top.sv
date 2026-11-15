module camera_sccb_id_top (
  input  logic       clk,
  input  logic       rst_n,
  output wire        cam_scl,
  inout  wire        cam_sda,
  output wire        cam_reset_n,
  output wire        cam_pwdn,
  output wire [3:0]  led
);
  // Open-drain SCCB lines. The board's camera socket supplies pull-ups.
  logic scl_low = 1'b0;
  logic sda_low = 1'b0;
  assign cam_scl = scl_low ? 1'b0 : 1'bz;
  assign cam_sda = sda_low ? 1'b0 : 1'bz;

  // The module schematic supplied by the user has its own 12 MHz oscillator.
  // No PL XCLK pin is used in this probe.
  assign cam_pwdn = 1'b0;
  logic [18:0] startup = '0;
  assign cam_reset_n = (startup >= 19'd250000);
  wire ready = (startup >= 19'd500000);
  always_ff @(posedge clk or negedge rst_n) begin
    if (!rst_n) startup <= '0;
    else if (!ready) startup <= startup + 1'b1;
  end

  logic [25:0] heartbeat = '0;
  always_ff @(posedge clk or negedge rst_n) begin
    if (!rst_n) heartbeat <= '0;
    else heartbeat <= heartbeat + 1'b1;
  end

  // One micro-step every 5 us: SCCB clock stays below 100 kHz.
  logic [7:0] divider = '0;
  wire tick = (divider == 8'd249);
  always_ff @(posedge clk or negedge rst_n) begin
    if (!rst_n) divider <= '0;
    else if (tick) divider <= '0;
    else divider <= divider + 1'b1;
  end

  typedef enum logic [4:0] {
    NEXT_OP,
    START_IDLE, START_DATA_LOW, START_CLOCK_LOW,
    TX_SETUP, TX_HIGH, TX_FALL,
    ACK_SETUP, ACK_HIGH, ACK_SAMPLE,
    RX_SETUP, RX_HIGH, RX_SAMPLE,
    NACK_SETUP, NACK_HIGH, NACK_END,
    STOP_LOW, STOP_CLOCK_HIGH, STOP_DONE,
    DONE
  } state_t;
  state_t state = NEXT_OP;
  logic [4:0] step = '0;
  logic [7:0] tx_byte = '0;
  logic [7:0] rx_byte = '0;
  logic [2:0] bit_index = '0;
  logic ack_seen = 1'b0;
  logic [7:0] id_high = '0;
  logic [7:0] id_low = '0;

  // Bank select FF=01, then read sensor-bank PIDH 0A and PIDL 0B.
  // Each read uses a register-address write followed by a separate read.
  always_ff @(posedge clk or negedge rst_n) begin
    if (!rst_n) begin
      state <= NEXT_OP;
      step <= '0;
      tx_byte <= '0;
      rx_byte <= '0;
      bit_index <= '0;
      scl_low <= 1'b0;
      sda_low <= 1'b0;
      ack_seen <= 1'b0;
      id_high <= '0;
      id_low <= '0;
    end else if (ready && tick) begin
      case (state)
        NEXT_OP: begin
          case (step)
            5'd0, 5'd5, 5'd9, 5'd14, 5'd18: state <= START_IDLE;
            5'd1, 5'd2, 5'd3, 5'd6, 5'd7,
            5'd10, 5'd15, 5'd16, 5'd19: begin
              case (step)
                5'd1, 5'd6, 5'd15: tx_byte <= 8'h60;
                5'd2: tx_byte <= 8'hff;
                5'd3: tx_byte <= 8'h01;
                5'd7: tx_byte <= 8'h0a;
                5'd10, 5'd19: tx_byte <= 8'h61;
                default: tx_byte <= 8'h0b;
              endcase
              bit_index <= 3'd7;
              state <= TX_SETUP;
            end
            5'd11, 5'd20: begin
              bit_index <= 3'd7;
              rx_byte <= '0;
              state <= RX_SETUP;
            end
            5'd12, 5'd21: state <= NACK_SETUP;
            5'd4, 5'd8, 5'd13, 5'd17, 5'd22: state <= STOP_LOW;
            default: state <= DONE;
          endcase
        end
        START_IDLE: begin
          scl_low <= 1'b0;
          sda_low <= 1'b0;
          state <= START_DATA_LOW;
        end
        START_DATA_LOW: begin
          sda_low <= 1'b1;
          state <= START_CLOCK_LOW;
        end
        START_CLOCK_LOW: begin
          scl_low <= 1'b1;
          step <= step + 1'b1;
          state <= NEXT_OP;
        end
        TX_SETUP: begin
          scl_low <= 1'b1;
          sda_low <= !tx_byte[bit_index];
          state <= TX_HIGH;
        end
        TX_HIGH: begin
          scl_low <= 1'b0;
          state <= TX_FALL;
        end
        TX_FALL: begin
          scl_low <= 1'b1;
          if (bit_index == 3'd0) state <= ACK_SETUP;
          else begin
            bit_index <= bit_index - 1'b1;
            state <= TX_SETUP;
          end
        end
        ACK_SETUP: begin
          sda_low <= 1'b0;
          state <= ACK_HIGH;
        end
        ACK_HIGH: begin
          scl_low <= 1'b0;
          state <= ACK_SAMPLE;
        end
        ACK_SAMPLE: begin
          if (!cam_sda) ack_seen <= 1'b1;
          scl_low <= 1'b1;
          step <= step + 1'b1;
          state <= NEXT_OP;
        end
        RX_SETUP: begin
          sda_low <= 1'b0;
          scl_low <= 1'b1;
          state <= RX_HIGH;
        end
        RX_HIGH: begin
          scl_low <= 1'b0;
          state <= RX_SAMPLE;
        end
        RX_SAMPLE: begin
          rx_byte[bit_index] <= cam_sda;
          scl_low <= 1'b1;
          if (bit_index == 3'd0) begin
            if (step == 5'd11) id_high <= {rx_byte[7:1], cam_sda};
            else id_low <= {rx_byte[7:1], cam_sda};
            step <= step + 1'b1;
            state <= NEXT_OP;
          end else begin
            bit_index <= bit_index - 1'b1;
            state <= RX_SETUP;
          end
        end
        NACK_SETUP: begin
          sda_low <= 1'b0;
          scl_low <= 1'b1;
          state <= NACK_HIGH;
        end
        NACK_HIGH: begin
          scl_low <= 1'b0;
          state <= NACK_END;
        end
        NACK_END: begin
          scl_low <= 1'b1;
          step <= step + 1'b1;
          state <= NEXT_OP;
        end
        STOP_LOW: begin
          scl_low <= 1'b1;
          sda_low <= 1'b1;
          state <= STOP_CLOCK_HIGH;
        end
        STOP_CLOCK_HIGH: begin
          scl_low <= 1'b0;
          state <= STOP_DONE;
        end
        STOP_DONE: begin
          sda_low <= 1'b0;
          step <= step + 1'b1;
          state <= NEXT_OP;
        end
        DONE: begin
          scl_low <= 1'b0;
          sda_low <= 1'b0;
        end
        default: state <= NEXT_OP;
      endcase
    end
  end

  assign led = {((id_low == 8'h41) || (id_low == 8'h42)),
                (id_high == 8'h26), ack_seen, heartbeat[25]};
endmodule
