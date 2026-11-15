module camera_passive_top (
  input  logic       clk,
  input  logic       rst_n,
  input  logic       cam_pclk,
  input  logic       cam_vsync,
  input  logic       cam_href,
  output logic [3:0] led
);
  logic [25:0] heartbeat = '0;
  logic [2:0] pclk_sync = '0;
  logic [2:0] vsync_sync = '0;
  logic [2:0] href_sync = '0;
  logic pclk_seen = 1'b0;
  logic vsync_seen = 1'b0;
  logic href_seen = 1'b0;

  always_ff @(posedge clk or negedge rst_n) begin
    if (!rst_n) begin
      heartbeat <= '0;
      pclk_sync <= '0;
      vsync_sync <= '0;
      href_sync <= '0;
      pclk_seen <= 1'b0;
      vsync_seen <= 1'b0;
      href_seen <= 1'b0;
    end else begin
      heartbeat <= heartbeat + 1'b1;
      pclk_sync <= {pclk_sync[1:0], cam_pclk};
      vsync_sync <= {vsync_sync[1:0], cam_vsync};
      href_sync <= {href_sync[1:0], cam_href};
      if (pclk_sync[2] ^ pclk_sync[1]) pclk_seen <= 1'b1;
      if (vsync_sync[2] ^ vsync_sync[1]) vsync_seen <= 1'b1;
      if (href_sync[2] ^ href_sync[1]) href_seen <= 1'b1;
    end
  end

  assign led = {href_seen, vsync_seen, pclk_seen, heartbeat[25]};
endmodule
