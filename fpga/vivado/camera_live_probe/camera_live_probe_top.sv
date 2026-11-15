module camera_live_probe_top (
  input  logic       clk,
  input  logic       rst_n,
  output wire        cam_scl,
  inout  wire        cam_sda,
  output wire        cam_reset_n,
  output wire        cam_pwdn,
  input  logic       cam_pclk,
  input  logic       cam_vsync,
  input  logic       cam_href,
  output wire [3:0]  led
);
  wire [3:0] id_led;
  camera_sccb_id_top u_id (
    .clk(clk), .rst_n(rst_n),
    .cam_scl(cam_scl), .cam_sda(cam_sda),
    .cam_reset_n(cam_reset_n), .cam_pwdn(cam_pwdn),
    .led(id_led)
  );

  logic [21:0] wait_count = '0;
  wire monitor = (wait_count >= 22'd2500000);
  logic [2:0] pclk_sync = '0;
  logic [2:0] vsync_sync = '0;
  logic [2:0] href_sync = '0;
  logic pclk_seen = 1'b0;
  logic vsync_seen = 1'b0;
  logic href_seen = 1'b0;

  always_ff @(posedge clk or negedge rst_n) begin
    if (!rst_n) begin
      wait_count <= '0;
      pclk_sync <= '0;
      vsync_sync <= '0;
      href_sync <= '0;
      pclk_seen <= 1'b0;
      vsync_seen <= 1'b0;
      href_seen <= 1'b0;
    end else begin
      if (!monitor) wait_count <= wait_count + 1'b1;
      pclk_sync <= {pclk_sync[1:0], cam_pclk};
      vsync_sync <= {vsync_sync[1:0], cam_vsync};
      href_sync <= {href_sync[1:0], cam_href};
      if (monitor) begin
        if (pclk_sync[2] ^ pclk_sync[1]) pclk_seen <= 1'b1;
        if (vsync_sync[2] ^ vsync_sync[1]) vsync_seen <= 1'b1;
        if (href_sync[2] ^ href_sync[1]) href_seen <= 1'b1;
      end
    end
  end

  assign led = {href_seen && id_led[2] && id_led[3],
                vsync_seen, pclk_seen, id_led[0]};
endmodule
