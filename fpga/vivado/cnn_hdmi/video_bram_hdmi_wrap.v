module video_bram_hdmi_wrap (
  input wire clk100,
  input wire rst_n,
  output wire video_clk,
  output wire video_en,
  output wire [3:0] video_we,
  output wire [31:0] video_addr,
  output wire [31:0] video_din,
  input wire [31:0] video_dout,
  output wire [2:0] hdmi_tx_p,
  output wire [2:0] hdmi_tx_n,
  output wire hdmi_clk_p,
  output wire hdmi_clk_n
);
  video_bram_hdmi u_video (
    .clk100(clk100), .rst_n(rst_n),
    .video_clk(video_clk), .video_en(video_en),
    .video_we(video_we), .video_addr(video_addr),
    .video_din(video_din), .video_dout(video_dout),
    .hdmi_tx_p(hdmi_tx_p), .hdmi_tx_n(hdmi_tx_n),
    .hdmi_clk_p(hdmi_clk_p), .hdmi_clk_n(hdmi_clk_n)
  );
endmodule
