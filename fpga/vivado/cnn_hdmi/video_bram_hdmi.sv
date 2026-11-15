// Read a 320x240 RGB565 framebuffer (two pixels per word) from BRAM and
// display each source pixel as a 2x2 block on 640x480 HDMI/DVI.
module video_bram_hdmi (
  input  wire        clk100,
  input  wire        rst_n,
  output wire        video_clk,
  output wire        video_en,
  output wire [3:0]  video_we,
  output wire [31:0] video_addr,
  output wire [31:0] video_din,
  input  wire [31:0] video_dout,
  output wire [2:0]  hdmi_tx_p,
  output wire [2:0]  hdmi_tx_n,
  output wire        hdmi_clk_p,
  output wire        hdmi_clk_n
);
  wire clk_fb, clk_fb_buf, clk_5x_raw, clk_pix_raw;
  wire clk_5x, clk_pix, locked;
  MMCME2_BASE #(
    .BANDWIDTH("OPTIMIZED"), .CLKIN1_PERIOD(10.0),
    .DIVCLK_DIVIDE(1), .CLKFBOUT_MULT_F(10.0),
    .CLKOUT0_DIVIDE_F(8.0), .CLKOUT1_DIVIDE(40)
  ) u_mmcm (
    .CLKIN1(clk100), .CLKFBIN(clk_fb_buf), .RST(~rst_n), .PWRDWN(1'b0),
    .CLKFBOUT(clk_fb), .CLKOUT0(clk_5x_raw), .CLKOUT1(clk_pix_raw),
    .LOCKED(locked)
  );
  BUFG u_fb_buf  (.I(clk_fb),     .O(clk_fb_buf));
  BUFG u_5x_buf  (.I(clk_5x_raw), .O(clk_5x));
  BUFG u_pix_buf (.I(clk_pix_raw),.O(clk_pix));

  assign video_clk = clk_pix;
  assign video_en = 1'b1;
  assign video_we = 4'b0000;
  assign video_din = 32'd0;

  logic [9:0] h = 0, v = 0;
  wire active = h < 10'd640 && v < 10'd480;
  wire [8:0] src_x = h[9:1];
  wire [7:0] src_y = v[8:1];
  wire [15:0] word_addr = ({8'd0, src_y} << 7) +
                          ({8'd0, src_y} << 5) + {7'd0, src_x[8:1]};
  assign video_addr = active ? {14'd0, word_addr, 2'b00} : 32'd0;

  logic [1:0] de_pipe = 0, hs_pipe = 2'b11, vs_pipe = 2'b11;
  logic [23:0] rgb_pipe = 0;
  logic sel_d = 0;
  wire [15:0] rgb565 = sel_d ? video_dout[31:16] : video_dout[15:0];
  always_ff @(posedge clk_pix) begin
    if (!rst_n || !locked) begin
      h <= 0;
      v <= 0;
      de_pipe <= 0;
      hs_pipe <= 2'b11;
      vs_pipe <= 2'b11;
      rgb_pipe <= 24'd0;
      sel_d <= 0;
    end else begin
      if (h == 10'd799) begin
        h <= 0;
        v <= (v == 10'd524) ? 10'd0 : v + 1'b1;
      end else h <= h + 1'b1;
      de_pipe <= {de_pipe[0], active};
      hs_pipe <= {hs_pipe[0], !(h >= 10'd656 && h < 10'd752)};
      vs_pipe <= {vs_pipe[0], !(v >= 10'd490 && v < 10'd492)};
      sel_d <= src_x[0];
      rgb_pipe <= {rgb565[15:11],rgb565[15:13],
                   rgb565[10:5],rgb565[10:9],
                   rgb565[4:0],rgb565[4:2]};
    end
  end

  rgb2dvi #(.kGenerateSerialClk(1'b0)) u_dvi (
    .TMDS_Clk_p(hdmi_clk_p), .TMDS_Clk_n(hdmi_clk_n),
    .TMDS_Data_p(hdmi_tx_p), .TMDS_Data_n(hdmi_tx_n),
    .aRst(!locked || !rst_n), .aRst_n(1'b1),
    .vid_pData(rgb_pipe), .vid_pVDE(de_pipe[1]),
    .vid_pHSync(hs_pipe[1]), .vid_pVSync(vs_pipe[1]),
    .PixelClk(clk_pix), .SerialClk(clk_5x)
  );
endmodule
