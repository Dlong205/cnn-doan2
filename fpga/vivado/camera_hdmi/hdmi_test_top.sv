module hdmi_test_top (
  input  wire       clk,
  input  wire       rst_n,
  output wire [2:0] hdmi_tx_p,
  output wire [2:0] hdmi_tx_n,
  output wire       hdmi_clk_p,
  output wire       hdmi_clk_n,
  output wire [3:0] led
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
  BUFG u_fb_buf  (.I(clk_fb),       .O(clk_fb_buf));
  BUFG u_5x_buf  (.I(clk_5x_raw),   .O(clk_5x));
  BUFG u_pix_buf (.I(clk_pix_raw),  .O(clk_pix));

  logic [9:0] h = 0;
  logic [9:0] v = 0;
  logic [23:0] rgb = 24'h000000;
  logic de = 0, hs = 1, vs = 1;
  always_ff @(posedge clk_pix) begin
    if (!locked || !rst_n) begin
      h <= 0; v <= 0;
      rgb <= 0; de <= 0; hs <= 1; vs <= 1;
    end else begin
      if (h == 799) begin
        h <= 0;
        v <= (v == 524) ? 0 : v + 1'b1;
      end else h <= h + 1'b1;
      de <= h < 640 && v < 480;
      hs <= !(h >= 656 && h < 752);
      vs <= !(v >= 490 && v < 492);
      if      (h < 80)  rgb <= 24'hFF0000;
      else if (h < 160) rgb <= 24'h00FF00;
      else if (h < 240) rgb <= 24'h0000FF;
      else if (h < 320) rgb <= 24'hFFFFFF;
      else if (h < 400) rgb <= 24'hFFFF00;
      else if (h < 480) rgb <= 24'h00FFFF;
      else if (h < 560) rgb <= 24'hFF00FF;
      else              rgb <= 24'h202020;
    end
  end

  rgb2dvi #(.kGenerateSerialClk(1'b0)) u_dvi (
    .TMDS_Clk_p(hdmi_clk_p), .TMDS_Clk_n(hdmi_clk_n),
    .TMDS_Data_p(hdmi_tx_p), .TMDS_Data_n(hdmi_tx_n),
    .aRst(!locked || !rst_n), .aRst_n(1'b1),
    .vid_pData(rgb), .vid_pVDE(de), .vid_pHSync(hs), .vid_pVSync(vs),
    .PixelClk(clk_pix), .SerialClk(clk_5x)
  );
  assign led = {locked, 2'b00, v[5]};
endmodule
