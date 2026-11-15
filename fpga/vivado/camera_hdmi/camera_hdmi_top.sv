module camera_hdmi_top (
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
  localparam int PIXELS = IMG_W * IMG_H;

  wire init_done;
  wire [3:0] init_led;
  camera_init_probe_top #(.NUM_REGS(217), .DVP_SP_VALUE(8'h08)) u_camera_init (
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

  // Two dual-clock BRAM frame banks. Camera writes one; HDMI reads the other.
  (* ram_style = "block" *) logic [7:0] frame0 [0:PIXELS-1];
  (* ram_style = "block" *) logic [7:0] frame1 [0:PIXELS-1];
  (* ASYNC_REG = "TRUE" *) logic [1:0] init_sync = 0;
  always_ff @(posedge cam_pclk) init_sync <= {init_sync[0], init_done};
  wire init_done_p = init_sync[1];

  logic href_q = 0, href_d = 0, vsync_q = 0, vsync_d = 0;
  logic capturing = 0, wr_bank = 0;
  logic ready_bank = 0, ready_toggle = 0;
  logic [9:0] byte_in_line = 0;
  logic [8:0] row = 0;
  logic [14:0] wr_count = 0;
  logic [15:0] gap_cnt = 0;
  wire href_rise = !href_d && href_q;
  wire href_fall = href_d && !href_q;
  wire vsync_fall = vsync_d && !vsync_q;
  wire gap_long = gap_cnt >= 16'd1024;
  wire in_blank = !href_q && gap_cnt >= 16'd256;
  // Keep two luma samples in each 8-byte group, on alternate rows. The OV2640
  // stream is U Y0 V Y1 (verified by byte-variance measurement): Y luma sits
  // at odd byte offsets, chroma at even offsets. Keeping offsets 0/2 would
  // display U/V chroma as gray (dark image + colour speckles).
  wire write_pixel = init_done_p && capturing && href_q &&
      row < 9'd288 && !row[0] && byte_in_line < 10'd704 &&
      (byte_in_line[2:0] == 3'd1 || byte_in_line[2:0] == 3'd5) &&
      wr_count < PIXELS;
  always_ff @(posedge cam_pclk) begin
    if (write_pixel) begin
      if (wr_bank) frame1[wr_count] <= cam_data;
      else         frame0[wr_count] <= cam_data;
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
      end else if (wr_count == PIXELS) begin
        capturing <= 0;
        ready_bank <= wr_bank;
        ready_toggle <= ~ready_toggle;
        wr_bank <= ~wr_bank;
      end else if (href_fall) begin
        byte_in_line <= 0;
        row <= row + 1'b1;
      end else if (href_q) begin
        byte_in_line <= byte_in_line + 1'b1;
        if (write_pixel) wr_count <= wr_count + 1'b1;
      end
    end
  end

  // VGA 640x480 at 25 MHz, roughly 59.5 Hz. A 3x image is centered.
  logic [9:0] h = 0, v = 0;
  logic [7:0] x_src = 0, y_src = 0;
  logic [1:0] x_rep = 0, y_rep = 0;
  logic [14:0] rd_addr = 0;
  logic [7:0] q0, q1;
  logic de_q = 0, hs_q = 1, vs_q = 1, region_q = 0;
  logic [2:0] ready_sync = 0;
  (* ASYNC_REG = "TRUE" *) logic [1:0] bank_sync = 0;
  logic seen_toggle = 0, pending_valid = 0, pending_bank = 0;
  logic display_bank = 0, frame_valid = 0;
  logic [7:0] frame_count = 0;
  wire in_region = h >= 56 && h < 584 && v >= 24 && v < 456;
  always_comb begin
    rd_addr = in_region ? (15'(y_src) * 15'd176 + 15'(x_src)) : 15'd0;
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
      x_rep <= 0; y_rep <= 0;
      de_q <= 0; hs_q <= 1; vs_q <= 1; region_q <= 0;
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
      region_q <= in_region;
      if (h == 799) begin
        h <= 0;
        x_src <= 0; x_rep <= 0;
        if (v == 524) begin
          v <= 0; y_src <= 0; y_rep <= 0;
        end else begin
          v <= v + 1'b1;
          if (v >= 24 && v < 456) begin
            if (y_rep == 2) begin y_rep <= 0; y_src <= y_src + 1'b1; end
            else y_rep <= y_rep + 1'b1;
          end
        end
      end else begin
        h <= h + 1'b1;
        if (h >= 56 && h < 584) begin
          if (x_rep == 2) begin x_rep <= 0; x_src <= x_src + 1'b1; end
          else x_rep <= x_rep + 1'b1;
        end
      end
    end
  end

  wire [7:0] gray = display_bank ? q1 : q0;
  wire [23:0] rgb = region_q && frame_valid ? {gray,gray,gray} :
      frame_valid ? (frame_count[0] ? 24'h003060 : 24'h006030) : 24'h800020;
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
