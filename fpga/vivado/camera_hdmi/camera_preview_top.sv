module camera_preview_top (
  input  wire       clk,
  input  wire       rst_n,
  inout  wire       cam_scl,
  inout  wire       cam_sda,
  output wire       cam_reset_n,
  output wire       cam_pwdn,
  input  wire       cam_pclk,
  input  wire       cam_vsync,
  input  wire       cam_href,
  input  wire [7:0] cam_data,
  output wire [2:0] hdmi_tx_p,
  output wire [2:0] hdmi_tx_n,
  output wire       hdmi_clk_p,
  output wire       hdmi_clk_n,
  output wire [3:0] led
);
  localparam int IMG_W = 176;
  localparam int IMG_H = 144;
  localparam int PAIRS_PER_LINE = IMG_W / 2;
  localparam int PAIRS = PAIRS_PER_LINE * IMG_H;

  wire init_done;
  wire [3:0] init_led;
`ifdef PREVIEW_CAMERA_BARS
  localparam bit SENSOR_BARS = 1'b1;
`else
  localparam bit SENSOR_BARS = 1'b0;
`endif
  camera_init_probe_top #(.NUM_REGS(217), .DVP_SP_VALUE(8'h08),
      .COLOR_BAR_ENABLE(SENSOR_BARS)) u_camera_init (
    .clk(clk), .rst_n(rst_n), .cam_scl(cam_scl), .cam_sda(cam_sda),
    .cam_reset_n(cam_reset_n), .cam_pwdn(cam_pwdn),
    .cam_pclk(cam_pclk), .cam_vsync(cam_vsync), .cam_href(cam_href),
    .init_done(init_done), .led(init_led), .sccb_ack_count()
  );

  wire clk_fb, clk_fb_buf, clk_5x_raw, clk_pix_raw;
  wire clk_5x, clk_pix, locked;
  MMCME2_BASE #(
    .BANDWIDTH("OPTIMIZED"), .CLKIN1_PERIOD(20.0),
    .DIVCLK_DIVIDE(1), .CLKFBOUT_MULT_F(15.0),
    .CLKOUT0_DIVIDE_F(6.0), .CLKOUT1_DIVIDE(30)
  ) u_mmcm (
    .CLKIN1(clk), .CLKFBIN(clk_fb_buf), .RST(~rst_n), .PWRDWN(1'b0),
    .CLKFBOUT(clk_fb), .CLKOUT0(clk_5x_raw), .CLKOUT1(clk_pix_raw),
    .LOCKED(locked)
  );
  BUFG u_fb_buf  (.I(clk_fb),      .O(clk_fb_buf));
  BUFG u_5x_buf  (.I(clk_5x_raw),  .O(clk_5x));
  BUFG u_pix_buf (.I(clk_pix_raw), .O(clk_pix));

  // U Y0 V Y1 per pair. Two BRAM banks separate camera writes from display reads.
  (* ram_style = "block" *) logic [31:0] frame0 [0:PAIRS-1];
  (* ram_style = "block" *) logic [31:0] frame1 [0:PAIRS-1];
  (* ASYNC_REG = "TRUE" *) logic [1:0] init_sync = 0;
  always_ff @(posedge cam_pclk) init_sync <= {init_sync[0], init_done};
  wire init_done_p = init_sync[1];

  logic href_q = 0, href_d = 0, vsync_q = 0, vsync_d = 0;
  logic capturing = 0, wr_bank = 0;
  logic ready_bank = 0, ready_toggle = 0;
  logic [9:0] byte_in_line = 0;
  logic [8:0] row = 0;
  logic [13:0] wr_count = 0;
  logic [15:0] gap_cnt = 0;
  logic [7:0] u_byte = 0, y0_byte = 0, v_byte = 0;
  wire href_rise = !href_d && href_q;
  wire href_fall = href_d && !href_q;
  wire vsync_fall = vsync_d && !vsync_q;
  wire gap_long = gap_cnt >= 16'd1024;
  wire in_blank = !href_q && gap_cnt >= 16'd256;
  // Keep the first two pixels of each four-pixel group on alternate rows.
  wire write_pair = init_done_p && capturing && href_q &&
      row < 9'd288 && !row[0] && byte_in_line < 10'd704 &&
      byte_in_line[2:0] == 3'd3 && wr_count < PAIRS;
  always_ff @(posedge cam_pclk) begin
    if (init_done_p && capturing && href_q && row < 9'd288 && !row[0] && byte_in_line < 10'd704) begin
      case (byte_in_line[2:0])
        3'd0: u_byte <= cam_data;
        3'd1: y0_byte <= cam_data;
        3'd2: v_byte <= cam_data;
        default: ;
      endcase
    end
    if (write_pair) begin
      if (wr_bank) frame1[wr_count] <= {u_byte, y0_byte, v_byte, cam_data};
      else         frame0[wr_count] <= {u_byte, y0_byte, v_byte, cam_data};
    end
  end
  always_ff @(posedge cam_pclk) begin
    href_d <= href_q;
    href_q <= cam_href;
    vsync_d <= vsync_q;
    vsync_q <= cam_vsync;
    if (!init_done_p) begin
      capturing <= 0;
      wr_bank <= 0;
      ready_bank <= 0;
      ready_toggle <= 0;
      byte_in_line <= 0;
      row <= 0;
      wr_count <= 0;
      gap_cnt <= 0;
    end else begin
      if (href_q) gap_cnt <= 0;
      else if (gap_cnt != 16'hffff) gap_cnt <= gap_cnt + 1'b1;
      if (!capturing) begin
        if ((vsync_fall && in_blank) || (href_rise && gap_long)) begin
          capturing <= 1;
          byte_in_line <= 0;
          row <= 0;
          wr_count <= 0;
        end
      end else if (wr_count == PAIRS) begin
        capturing <= 0;
        ready_bank <= wr_bank;
        ready_toggle <= ~ready_toggle;
        wr_bank <= ~wr_bank;
      end else if (href_fall) begin
        byte_in_line <= 0;
        row <= row + 1'b1;
      end else if (href_q) begin
        byte_in_line <= byte_in_line + 1'b1;
        if (write_pair) wr_count <= wr_count + 1'b1;
      end
    end
  end

  // Fill all 640x480 HDMI pixels with nearest-neighbor scaling from 176x144.
  logic [9:0] h = 0, v = 0;
  logic [7:0] x_src = 0, y_src = 0;
  logic [9:0] x_frac = 0, y_frac = 0;
  logic [13:0] rd_addr = 0;
  logic [31:0] q0, q1;
  logic de_q = 0, hs_q = 1, vs_q = 1, x_odd_q = 0;
  logic [2:0] ready_sync = 0;
  (* ASYNC_REG = "TRUE" *) logic [1:0] bank_sync = 0;
  logic seen_toggle = 0, pending_valid = 0, pending_bank = 0;
  logic display_bank = 0, frame_valid = 0;
  logic [7:0] frame_count = 0;
  always_comb begin
    rd_addr = (h < 640 && v < 480) ? (14'(y_src) * 14'd88 + 14'(x_src >> 1)) : 14'd0;
  end
  always_ff @(posedge clk_pix) begin
    q0 <= frame0[rd_addr];
    q1 <= frame1[rd_addr];
  end
  always_ff @(posedge clk_pix) begin
    ready_sync <= {ready_sync[1:0], ready_toggle};
    bank_sync <= {bank_sync[0], ready_bank};
    if (!locked || !rst_n) begin
      h <= 0; v <= 0; x_src <= 0; y_src <= 0;
      x_frac <= 0; y_frac <= 0;
      de_q <= 0; hs_q <= 1; vs_q <= 1; x_odd_q <= 0;
      seen_toggle <= 0; pending_valid <= 0; pending_bank <= 0;
      display_bank <= 0; frame_valid <= 0; frame_count <= 0;
    end else begin
      if (ready_sync[2] != seen_toggle) begin
        seen_toggle <= ready_sync[2];
        pending_valid <= 1;
        pending_bank <= bank_sync[1];
      end
      if (h == 0 && v == 480 && pending_valid) begin
        display_bank <= pending_bank;
        frame_valid <= 1;
        frame_count <= frame_count + 1'b1;
        pending_valid <= 0;
      end
      de_q <= h < 640 && v < 480;
      hs_q <= !(h >= 656 && h < 752);
      vs_q <= !(v >= 490 && v < 492);
      x_odd_q <= x_src[0];
      if (h == 799) begin
        h <= 0;
        x_src <= 0; x_frac <= 0;
        if (v == 524) begin
          v <= 0; y_src <= 0; y_frac <= 0;
        end else begin
          v <= v + 1'b1;
          if (v < 480) begin
            if (y_frac + 10'd144 >= 10'd480) begin
              y_frac <= y_frac + 10'd144 - 10'd480;
              y_src <= y_src + 1'b1;
            end else y_frac <= y_frac + 10'd144;
          end
        end
      end else begin
        h <= h + 1'b1;
        if (h < 640) begin
          if (x_frac + 10'd176 >= 10'd640) begin
            x_frac <= x_frac + 10'd176 - 10'd640;
            x_src <= x_src + 1'b1;
          end else x_frac <= x_frac + 10'd176;
        end
      end
    end
  end

  // OV2640 output phase was measured on the UART capture as U Y0 V Y1.
  wire [31:0] pair_data = display_bank ? q1 : q0;
  wire [7:0] y_byte = x_odd_q ? pair_data[7:0] : pair_data[23:16];
  wire signed [15:0] yy = $signed({1'b0, y_byte}) - 16'sd16;
  wire signed [15:0] uu = $signed({1'b0, pair_data[31:24]}) - 16'sd128;
  wire signed [15:0] vv = $signed({1'b0, pair_data[15:8]}) - 16'sd128;
  wire signed [31:0] y_scaled = yy * 16'sd298;
  wire signed [31:0] r_scaled = y_scaled + vv * 16'sd409;
  wire signed [31:0] g_scaled = y_scaled - uu * 16'sd100 - vv * 16'sd208;
  wire signed [31:0] b_scaled = y_scaled + uu * 16'sd516;
  function automatic [7:0] clip8(input signed [31:0] value);
    if (value < 0) clip8 = 0;
    else if (value > 255) clip8 = 255;
    else clip8 = value[7:0];
  endfunction
`ifdef PREVIEW_GRAY_ONLY
  wire [23:0] rgb = frame_valid ? {y_byte, y_byte, y_byte} : 24'h101010;
`else
  wire [23:0] rgb = frame_valid ?
      {clip8(r_scaled >>> 8), clip8(g_scaled >>> 8), clip8(b_scaled >>> 8)} : 24'h101010;
`endif
  rgb2dvi #(.kGenerateSerialClk(1'b0)) u_dvi (
    .TMDS_Clk_p(hdmi_clk_p), .TMDS_Clk_n(hdmi_clk_n),
    .TMDS_Data_p(hdmi_tx_p), .TMDS_Data_n(hdmi_tx_n),
    .aRst(!locked || !rst_n), .aRst_n(1'b1),
    .vid_pData(rgb), .vid_pVDE(de_q), .vid_pHSync(hs_q), .vid_pVSync(vs_q),
    .PixelClk(clk_pix), .SerialClk(clk_5x)
  );
  logic [24:0] heartbeat = 0;
  always_ff @(posedge clk) heartbeat <= heartbeat + 1'b1;
  assign led = {frame_count >= 2, frame_valid, init_done, heartbeat[24]};
endmodule
