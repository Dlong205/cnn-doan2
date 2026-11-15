module camera_diag_top (
  input  logic       clk,
  input  logic       rst_n,
  inout  wire        cam_scl,
  inout  wire        cam_sda,
  output wire        cam_reset_n,
  output wire        cam_pwdn,
  input  logic       cam_pclk,
  input  logic       cam_vsync,
  input  logic       cam_href,
  input  logic [7:0] cam_data,
  output wire        uart_tx_pin,
  output wire [3:0]  led
);
  wire init_done;
  wire [3:0] init_led;
  camera_init_probe_top #(.NUM_REGS(217), .DVP_SP_VALUE(8'h08)) u_init (
    .clk(clk), .rst_n(rst_n), .cam_scl(cam_scl), .cam_sda(cam_sda),
    .cam_reset_n(cam_reset_n), .cam_pwdn(cam_pwdn),
    .cam_pclk(cam_pclk), .cam_vsync(cam_vsync), .cam_href(cam_href),
    .init_done(init_done), .led(init_led)
  );

  logic [2:0] pclk_s = '0, vsync_s = '0, href_s = '0;
  logic [7:0] data_s0 = '0, data_s1 = '0;
  wire pclk_edge = pclk_s[2] ^ pclk_s[1];
  wire vsync_edge = vsync_s[2] ^ vsync_s[1];
  wire href_edge = href_s[2] ^ href_s[1];
  logic [15:0] pclk_count = '0, vsync_count = '0, href_count = '0;
  logic [15:0] active_count = '0, nonzero_count = '0;
  logic [28:0] wait_count = '0;
  logic ready = 1'b0;
  logic [2:0] levels_seen = '0;
  logic [15:0] line_pclk = '0, last_line_pclk = '0;
  logic [15:0] min_line_pclk = 16'hffff, max_line_pclk = '0;
  always_ff @(posedge clk or negedge rst_n) begin
    if (!rst_n) begin
      pclk_s <= '0; vsync_s <= '0; href_s <= '0;
      data_s0 <= '0; data_s1 <= '0;
      pclk_count <= '0; vsync_count <= '0; href_count <= '0;
      active_count <= '0; nonzero_count <= '0;
      wait_count <= '0; ready <= 1'b0; levels_seen <= '0;
      line_pclk <= '0; last_line_pclk <= '0;
      min_line_pclk <= 16'hffff; max_line_pclk <= '0;
    end else begin
      pclk_s <= {pclk_s[1:0], cam_pclk};
      vsync_s <= {vsync_s[1:0], cam_vsync};
      href_s <= {href_s[1:0], cam_href};
      data_s0 <= cam_data;
      data_s1 <= data_s0;
      if (init_done && !ready) begin
        if (wait_count == 29'd500000000) ready <= 1'b1;
        else wait_count <= wait_count + 1'b1;
        levels_seen <= levels_seen | {vsync_s[1], href_s[1], pclk_s[1]};
        if (href_edge && !href_s[1]) begin
          last_line_pclk <= line_pclk;
          if (line_pclk != 0 && line_pclk < min_line_pclk)
            min_line_pclk <= line_pclk;
          if (line_pclk > max_line_pclk) max_line_pclk <= line_pclk;
          line_pclk <= '0;
        end else if (pclk_edge && href_s[1] && line_pclk != 16'hffff) begin
          line_pclk <= line_pclk + 1'b1;
        end
        if (pclk_edge && pclk_count != 16'hffff) pclk_count <= pclk_count + 1'b1;
        if (vsync_edge && vsync_count != 16'hffff) vsync_count <= vsync_count + 1'b1;
        if (href_edge && href_count != 16'hffff) href_count <= href_count + 1'b1;
        if (pclk_edge && href_s[1] && active_count != 16'hffff)
          active_count <= active_count + 1'b1;
        if (pclk_edge && href_s[1] && data_s1 != 0 && nonzero_count != 16'hffff)
          nonzero_count <= nonzero_count + 1'b1;
      end
    end
  end

  // DB26 + five 16-bit counters + observed flags + PCLK/line min/max/current.
  function automatic logic [7:0] packet_byte(input logic [4:0] index);
    case (index)
      0: packet_byte = 8'h44; 1: packet_byte = 8'h42;
      2: packet_byte = 8'h32; 3: packet_byte = 8'h36;
      4: packet_byte = pclk_count[7:0]; 5: packet_byte = pclk_count[15:8];
      6: packet_byte = vsync_count[7:0]; 7: packet_byte = vsync_count[15:8];
      8: packet_byte = href_count[7:0]; 9: packet_byte = href_count[15:8];
      10: packet_byte = active_count[7:0]; 11: packet_byte = active_count[15:8];
      12: packet_byte = nonzero_count[7:0]; 13: packet_byte = nonzero_count[15:8];
      14: packet_byte = {5'b0, levels_seen};
      15: packet_byte = last_line_pclk[7:0];
      16: packet_byte = last_line_pclk[15:8];
      17: packet_byte = min_line_pclk[7:0];
      18: packet_byte = min_line_pclk[15:8];
      19: packet_byte = max_line_pclk[7:0];
      20: packet_byte = max_line_pclk[15:8];
      default: packet_byte = {5'b0, vsync_s[1], href_s[1], pclk_s[1]};
    endcase
  endfunction

  logic [7:0] tx_data = '0;
  logic tx_start = 1'b0;
  wire tx_busy;
  uart_tx #(.CLKS_PER_BIT(434)) u_uart (
    .clk(clk), .rst_n(rst_n), .start(tx_start), .data(tx_data),
    .tx(uart_tx_pin), .busy(tx_busy)
  );
  typedef enum logic [2:0] {WAIT, LOAD, START, BUSY, END_BYTE, DONE} tx_state_t;
  tx_state_t tx_state = WAIT;
  logic [4:0] tx_index = '0;
  always_ff @(posedge clk or negedge rst_n) begin
    if (!rst_n) begin
      tx_state <= WAIT; tx_index <= '0; tx_start <= 1'b0; tx_data <= '0;
    end else begin
      tx_start <= 1'b0;
      case (tx_state)
        WAIT: if (ready) tx_state <= LOAD;
        LOAD: begin tx_data <= packet_byte(tx_index); tx_state <= START; end
        START: begin tx_start <= 1'b1; tx_state <= BUSY; end
        BUSY: if (tx_busy) tx_state <= END_BYTE;
        END_BYTE: if (!tx_busy) begin
          if (tx_index == 5'd21) tx_state <= DONE;
          else begin tx_index <= tx_index + 1'b1; tx_state <= LOAD; end
        end
        DONE: tx_state <= DONE;
        default: tx_state <= WAIT;
      endcase
    end
  end
  assign led = {ready, (active_count != 0), (vsync_count != 0), init_led[0]};
endmodule
