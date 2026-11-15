module camera_snapshot_top (
  input  logic       clk,
  input  logic       rst_n,
  output wire        cam_scl,
  output wire        cam_sda,
  output wire        cam_reset_n,
  output wire        cam_pwdn,
  input  logic       cam_pclk,
  input  logic       cam_vsync,
  input  logic       cam_href,
  input  logic [7:0] cam_data,
  output wire        uart_tx_pin,
  output wire [3:0]  led
);
  localparam int WIDTH = 176;
  localparam int HEIGHT = 144;
  localparam int BYTES = WIDTH * HEIGHT * 2;

  wire init_done;
  wire [3:0] init_led;
  // A fixed divider of 8 keeps DVP PCLK comfortably below the 50 MHz
  // sampling clock; 0x82 enables the sensor's automatic DVP speed mode.
  camera_init_probe_top #(.NUM_REGS(217), .DVP_SP_VALUE(8'h08)) u_init (
    .clk(clk), .rst_n(rst_n), .cam_scl(cam_scl), .cam_sda(cam_sda),
    .cam_reset_n(cam_reset_n), .cam_pwdn(cam_pwdn),
    .cam_pclk(cam_pclk), .cam_vsync(cam_vsync), .cam_href(cam_href),
    .init_done(init_done), .led(init_led)
  );

  // =====================================================================
  // PCLK domain: capture. CIF YUV422 is 352 x 288 x 2 bytes. Keep every
  // second pixel pair (all four YUV bytes) and every second row -> one
  // 176x144 YUYV stream; the PC renders color and extracts Y grayscale.
  // Pixels are written into dual-clock BRAM ON THE SENSOR PCLK ITSELF (not
  // oversampled) so the data is latched inside its valid window; the UART
  // side reads the BRAM from the 50 MHz domain.
  // =====================================================================
  logic [7:0] frame_mem [0:BYTES-1];

  (* ASYNC_REG = "TRUE" *) logic [1:0] init_sync = 2'b00;
  always @(posedge cam_pclk) init_sync <= {init_sync[0], init_done};
  wire init_done_p = init_sync[1];

  logic        href_q = 1'b0, href_d = 1'b0;
  logic        vsync_q = 1'b0, vsync_d = 1'b0;
  logic        capturing = 1'b0;
  logic        frame_done_p = 1'b0;
  logic [9:0]  byte_in_line = 10'd0;
  logic [8:0]  row = 9'd0;
  logic [15:0] wr_count = 16'd0;
  logic [15:0] wr_latch = 16'd0;
  logic [15:0] gap_cnt = 16'd0;

  wire href_rise = !href_d && href_q;
  wire href_fall = href_d && !href_q;
  wire vsync_fall_p = vsync_d && !vsync_q;
  // V-blank gap between frames is many times longer than the horizontal
  // blank between lines; anchor the frame after a long HREF-low stretch.
  wire gap_long = (gap_cnt >= 16'd1024);
  wire in_blank = !href_q && (gap_cnt >= 16'd256);

  always @(posedge cam_pclk) begin
    href_d  <= href_q;
    vsync_d <= vsync_q;
    href_q  <= cam_href;
    vsync_q <= cam_vsync;
    if (!init_done_p) begin
      capturing    <= 1'b0;
      frame_done_p <= 1'b0;
      byte_in_line <= 10'd0;
      row          <= 9'd0;
      wr_count     <= 16'd0;
      gap_cnt      <= 16'd0;
    end else if (!frame_done_p) begin
      if (href_q) gap_cnt <= 16'd0;
      else if (gap_cnt != 16'hFFFF) gap_cnt <= gap_cnt + 16'd1;

      if (!capturing) begin
        // Prefer VSYNC when it works, fall back to V-blank gap detection.
        if ((vsync_fall_p && in_blank) || (href_rise && gap_long)) begin
          capturing    <= 1'b1;
          byte_in_line <= 10'd0;
          row          <= 9'd0;
          wr_count     <= 16'd0;
        end
      end else if (wr_count == BYTES) begin
        capturing    <= 1'b0;
        frame_done_p <= 1'b1;
        wr_latch     <= wr_count;
      end else if (href_fall) begin
        byte_in_line <= 10'd0;
        row          <= row + 9'd1;
      end else if (href_q) begin
        if (row < 9'd288 && !row[0] && byte_in_line < 10'd704 &&
            byte_in_line[2] == 0 && wr_count < BYTES) begin
          frame_mem[wr_count] <= cam_data;
          wr_count <= wr_count + 16'd1;
        end
        byte_in_line <= byte_in_line + 10'd1;
      end
    end
  end

  // =====================================================================
  // 50 MHz domain: UART sender. Reads header values from registers and
  // pixel payload from the dual-clock BRAM.
  // =====================================================================
  (* ASYNC_REG = "TRUE" *) logic [1:0] done_sync = 2'b00;
  always_ff @(posedge clk) done_sync <= {done_sync[0], frame_done_p};
  wire frame_done = done_sync[1];

  logic [15:0] rd_addr = '0;
  logic [7:0] mem_q;
  always_ff @(posedge clk) mem_q <= frame_mem[rd_addr];

  logic tx_start;
  logic [7:0] tx_data = '0;
  wire tx_busy;
  uart_tx #(.CLKS_PER_BIT(434)) u_tx (
    .clk(clk), .rst_n(rst_n), .start(tx_start), .data(tx_data),
    .tx(uart_tx_pin), .busy(tx_busy)
  );

  typedef enum logic [3:0] {
    WAIT_FRAME, HEADER, DATA_ADDR, DATA_WAIT1, DATA_WAIT2,
    TX_START, TX_BUSY, TX_END, FINISHED
  } tx_state_t;
  tx_state_t tx_state = WAIT_FRAME;
  logic [3:0] header_index = '0;
  logic [15:0] tx_count = '0;
  logic [15:0] saved_count = '0;
  logic sent_all = 1'b0;
  // Watchdog on the 50 MHz side: if PCLK/capture stalls, still report a
  // header with count 0 after 5 s so the host sees a diagnosable packet.
  logic [28:0] wd = '0;
  wire watchdog = (wd == 29'd250000000);
  assign tx_start = (tx_state == TX_START);

  // Packet: "OV26", width u16le, height u16le, payload length u16le, data.
  always_ff @(posedge clk or negedge rst_n) begin
    if (!rst_n) begin
      tx_state <= WAIT_FRAME;
      header_index <= '0;
      tx_count <= '0;
      saved_count <= '0;
      rd_addr <= '0;
      tx_data <= '0;
      sent_all <= 1'b0;
      wd <= '0;
    end else begin
      case (tx_state)
        WAIT_FRAME: begin
          if (frame_done || watchdog) begin
            saved_count <= frame_done ? wr_latch : 16'd0;
            header_index <= '0;
            tx_state <= HEADER;
          end else if (wd != 29'd250000000) begin
            wd <= wd + 1'b1;
          end
        end
        HEADER: begin
          case (header_index)
            4'd0: tx_data <= 8'h4f; // O
            4'd1: tx_data <= 8'h56; // V
            4'd2: tx_data <= 8'h32; // 2
            4'd3: tx_data <= 8'h36; // 6
            4'd4: tx_data <= WIDTH[7:0];
            4'd5: tx_data <= WIDTH[15:8];
            4'd6: tx_data <= HEIGHT[7:0];
            4'd7: tx_data <= HEIGHT[15:8];
            4'd8: tx_data <= saved_count[7:0];
            default: tx_data <= saved_count[15:8];
          endcase
          tx_state <= TX_START;
        end
        DATA_ADDR: begin
          rd_addr <= tx_count;
          tx_state <= DATA_WAIT1;
        end
        DATA_WAIT1: tx_state <= DATA_WAIT2;
        DATA_WAIT2: begin
          tx_data <= mem_q;
          tx_state <= TX_START;
        end
        TX_START: tx_state <= TX_BUSY;
        TX_BUSY: if (tx_busy) tx_state <= TX_END;
        TX_END: if (!tx_busy) begin
          if (header_index < 4'd10) begin
            header_index <= header_index + 1'b1;
            if (header_index == 4'd9) begin
              if (saved_count == 0) tx_state <= FINISHED;
              else tx_state <= DATA_ADDR;
            end else tx_state <= HEADER;
          end else if (tx_count + 1'b1 == saved_count) begin
            sent_all <= 1'b1;
            tx_state <= FINISHED;
          end else begin
            tx_count <= tx_count + 1'b1;
            tx_state <= DATA_ADDR;
          end
        end
        FINISHED: tx_state <= FINISHED;
        default: tx_state <= WAIT_FRAME;
      endcase
    end
  end

  assign led = {sent_all, (saved_count == BYTES && frame_done),
                frame_done, init_led[0]};
endmodule
