module camera_capture_core (
  input  wire        clk,
  input  wire        rst_n,
  inout  wire        cam_scl,
  inout  wire        cam_sda,
  output wire        cam_reset_n,
  output wire        cam_pwdn,
  input  wire        cam_pclk,
  input  wire        cam_vsync,
  input  wire        cam_href,
  input  wire [7:0]  cam_data,
  output wire        bram_clk,
  output wire        bram_en,
  output wire [31:0] bram_addr,
  output wire [3:0]  bram_we,
  output wire [31:0] bram_din,
  input  wire [31:0] bram_dout,
  output wire [3:0]  led
);
  // CIF YUV422 352x288: giu 2 byte dau moi 4 byte va moi hang thu 2
  // -> 2 anh xam 176x144 (2 pha byte) = 50688 byte.
  // BRAM 64KB: byte 0..3 = "SNAP", 4..7 = count u32le, 8.. = payload.
  localparam WIDTH = 176;
  localparam HEIGHT = 144;
  localparam BYTES = WIDTH * HEIGHT * 2;

  wire init_done;
  wire [3:0] init_led;
  wire [15:0] sccb_ack_count;
  camera_init_probe_top u_init (
    .clk(clk), .rst_n(rst_n), .cam_scl(cam_scl), .cam_sda(cam_sda),
    .cam_reset_n(cam_reset_n), .cam_pwdn(cam_pwdn),
    .cam_pclk(cam_pclk), .cam_vsync(cam_vsync), .cam_href(cam_href),
    .init_done(init_done), .led(init_led), .sccb_ack_count(sccb_ack_count)
  );

  reg [2:0] pclk_sync = 3'd0;
  reg [2:0] vsync_sync = 3'd0;
  reg [2:0] href_sync = 3'd0;
  reg [7:0] data_sync0 = 8'd0;
  reg [7:0] data_sync1 = 8'd0;
  wire pclk_rise = !pclk_sync[2] && pclk_sync[1];
  wire pclk_fall = pclk_sync[2] && !pclk_sync[1];
  wire vsync_rise = !vsync_sync[2] && vsync_sync[1];
  wire vsync_fall = vsync_sync[2] && !vsync_sync[1];
  wire href_rise = !href_sync[2] && href_sync[1];
  wire href_fall = href_sync[2] && !href_sync[1];
  reg capturing = 1'b0;
  reg frame_done = 1'b0;
  reg [9:0] byte_in_line = 10'd0;
  reg [8:0] row = 9'd0;
  reg [15:0] wr_count = 16'd0;
  reg [26:0] capture_timeout = 27'd0;
  reg hdr_active = 1'b0;
  reg [4:0] hdr_idx = 5'd0;
  reg hdr_done = 1'b0;
  // Bo dem chan doan (chi dung khi wr_count==0)
  reg [15:0] diag_pclk = 16'd0;
  reg [15:0] diag_vsync = 16'd0;
  reg [15:0] diag_href = 16'd0;
  reg [15:0] diag_raw = 16'd0;
  reg [15:0] diag_rowmax = 16'd0;
  reg        diag_started = 1'b0;
  reg [7:0]  diag_or_fall = 8'd0;
  reg [7:0]  diag_or_all = 8'd0;
  // Dem canh tung chan rieng (bao hoa 255) de biet day nao song
  reg [7:0]  cnt_pclk = 8'd0;
  reg [7:0]  cnt_vsync = 8'd0;
  reg [7:0]  cnt_href = 8'd0;
  reg [2:0]  dsync [0:7];
  reg [7:0]  cnt_d [0:7];
  reg [10:0] lvl = 11'd0;
  integer    di;
  wire [4:0] hdr_last = 5'd23;
  wire capture_write = rst_n && init_done && !frame_done && !hdr_active &&
      !vsync_sync[1] && href_sync[1] && pclk_fall && capturing &&
      row < 9'd288 && !row[0] &&
      byte_in_line < 10'd704 && byte_in_line[1:0] < 2 && wr_count < BYTES;

  always @(posedge clk or negedge rst_n) begin
    if (!rst_n) begin
      pclk_sync <= 3'd0;
      vsync_sync <= 3'd0;
      href_sync <= 3'd0;
      data_sync0 <= 8'd0;
      data_sync1 <= 8'd0;
      capturing <= 1'b0;
      frame_done <= 1'b0;
      byte_in_line <= 10'd0;
      row <= 9'd0;
      wr_count <= 16'd0;
      capture_timeout <= 27'd0;
      hdr_active <= 1'b0;
      hdr_idx <= 5'd0;
      hdr_done <= 1'b0;
      diag_pclk <= 16'd0;
      diag_vsync <= 16'd0;
      diag_href <= 16'd0;
      diag_raw <= 16'd0;
      diag_rowmax <= 16'd0;
      diag_started <= 1'b0;
      diag_or_fall <= 8'd0;
      diag_or_all <= 8'd0;
      cnt_pclk <= 8'd0;
      cnt_vsync <= 8'd0;
      cnt_href <= 8'd0;
      for (di = 0; di < 8; di = di + 1) begin
        dsync[di] <= 3'd0;
        cnt_d[di] <= 8'd0;
      end
    end else begin
      pclk_sync <= {pclk_sync[1:0], cam_pclk};
      vsync_sync <= {vsync_sync[1:0], cam_vsync};
      href_sync <= {href_sync[1:0], cam_href};
      data_sync0 <= cam_data;
      data_sync1 <= data_sync0;
      if (pclk_sync[2] ^ pclk_sync[1]) begin
        if (cnt_pclk != 8'hFF) cnt_pclk <= cnt_pclk + 8'd1;
      end
      if (vsync_sync[2] ^ vsync_sync[1]) begin
        if (cnt_vsync != 8'hFF) cnt_vsync <= cnt_vsync + 8'd1;
      end
      if (href_sync[2] ^ href_sync[1]) begin
        if (cnt_href != 8'hFF) cnt_href <= cnt_href + 8'd1;
      end
      for (di = 0; di < 8; di = di + 1) begin
        dsync[di] <= {dsync[di][1:0], cam_data[di]};
        if (dsync[di][2] ^ dsync[di][1]) begin
          if (cnt_d[di] != 8'hFF) cnt_d[di] <= cnt_d[di] + 8'd1;
        end
      end
      lvl <= {cam_href, cam_vsync, cam_pclk, cam_data};
      if (!init_done) begin
        capturing <= 1'b0;
        frame_done <= 1'b0;
        byte_in_line <= 10'd0;
        row <= 9'd0;
        wr_count <= 16'd0;
        capture_timeout <= 27'd0;
        hdr_active <= 1'b0;
        hdr_idx <= 5'd0;
        hdr_done <= 1'b0;
        diag_pclk <= 16'd0;
        diag_vsync <= 16'd0;
        diag_href <= 16'd0;
        diag_raw <= 16'd0;
        diag_rowmax <= 16'd0;
        diag_started <= 1'b0;
        diag_or_fall <= 8'd0;
        diag_or_all <= 8'd0;
      end else begin
        if (hdr_active) begin
          if (hdr_idx == hdr_last) begin
            hdr_active <= 1'b0;
            hdr_done <= 1'b1;
          end else begin
            hdr_idx <= hdr_idx + 1'b1;
          end
        end
        if (!frame_done) begin
          if (pclk_rise && !diag_pclk[15]) diag_pclk <= diag_pclk + 16'd1;
          if (vsync_rise && !diag_vsync[15]) diag_vsync <= diag_vsync + 16'd1;
          if (href_rise && !diag_href[15]) diag_href <= diag_href + 16'd1;
          if (capturing && pclk_rise && href_sync[1] && !diag_raw[15])
            diag_raw <= diag_raw + 16'd1;
          if (capturing && {7'd0, row} > diag_rowmax) diag_rowmax <= {7'd0, row};
          if (capturing) diag_started <= 1'b1;
          if (capturing && pclk_fall && href_sync[1])
            diag_or_fall <= diag_or_fall | data_sync1;
          diag_or_all <= diag_or_all | cam_data;
          if (capture_timeout == 27'd100000000) begin
            capturing <= 1'b0;
            frame_done <= 1'b1;
            hdr_active <= 1'b1;
            hdr_idx <= 5'd0;
          end else begin
            capture_timeout <= capture_timeout + 1'b1;
          end
          if (!capturing) begin
            if (vsync_fall || href_rise) begin
              capturing <= 1'b1;
              byte_in_line <= 10'd0;
              row <= 9'd0;
              wr_count <= 16'd0;
            end
          end else if (vsync_rise || wr_count == BYTES) begin
            capturing <= 1'b0;
            frame_done <= 1'b1;
            hdr_active <= 1'b1;
            hdr_idx <= 5'd0;
          end else if (href_fall) begin
            byte_in_line <= 10'd0;
            row <= row + 1'b1;
          end else if (pclk_fall && href_sync[1]) begin
            byte_in_line <= byte_in_line + 1'b1;
            if (capture_write) wr_count <= wr_count + 1'b1;
          end
        end
      end
    end
  end

  // BRAM port B 32-bit. Pixel tai addr 8..8+wr_count-1. Chan doan tai DIA CHI
  // CO DINH 24..39. Thu tu ghi: diag (24..39) -> count (4..7) -> magic (0..3).
  wire [15:0] hdr_count_val = wr_count;
  reg [15:0] diag_word_data;
  always @* begin
    case (hdr_idx[4:1])
      4'd0: diag_word_data = {cnt_vsync, cnt_pclk};
      4'd1: diag_word_data = {cnt_d[0], cnt_href};
      4'd2: diag_word_data = {cnt_d[2], cnt_d[1]};
      4'd3: diag_word_data = {cnt_d[4], cnt_d[3]};
      4'd4: diag_word_data = {cnt_d[6], cnt_d[5]};
      4'd5: diag_word_data = {5'd0, lvl};
      4'd6: diag_word_data = sccb_ack_count;
      default: diag_word_data = 16'hA5A5;
    endcase
  end
  reg [7:0] hdr_byte;
  reg [15:0] hdr_addr_r;
  always @* begin
    if (hdr_idx < 5'd16) begin
      // 16 byte chan doan tai dia chi co dinh 24..39
      hdr_addr_r = 16'd24 + {11'd0, hdr_idx};
      hdr_byte = hdr_idx[0] ? diag_word_data[15:8] : diag_word_data[7:0];
    end else if (hdr_idx < 5'd20) begin
      // count u32le tai addr 4..7
      hdr_addr_r = 16'd4 + {12'd0, hdr_idx - 5'd16};
      case (hdr_idx[1:0])
        2'd0: hdr_byte = hdr_count_val[7:0];
        2'd1: hdr_byte = hdr_count_val[15:8];
        default: hdr_byte = 8'h00;
      endcase
    end else begin
      // magic "SNAP" tai addr 0..3, ghi cuoi cung
      hdr_addr_r = 16'd0 + {12'd0, hdr_idx - 5'd20};
      case (hdr_idx - 5'd20)
        5'd0: hdr_byte = 8'h53;
        5'd1: hdr_byte = 8'h4e;
        5'd2: hdr_byte = 8'h41;
        default: hdr_byte = 8'h50;
      endcase
    end
  end
  wire bram_wr = capture_write || hdr_active;
  wire [15:0] byte_addr = hdr_active ? hdr_addr_r : (16'd8 + wr_count);
  wire [7:0]  byte_din  = hdr_active ? hdr_byte : data_sync1;

  assign bram_clk = clk;
  assign bram_en  = bram_wr;
  assign bram_we  = bram_wr ? (4'b0001 << byte_addr[1:0]) : 4'b0000;
  // addrb cua blk_mem_gen la dia chi BYTE (word = addrb[15:2])
  assign bram_addr = {16'd0, byte_addr};
  assign bram_din  = {4{byte_din}};

  assign led = {hdr_done, (wr_count == BYTES && frame_done),
                frame_done, init_led[0]};
endmodule
