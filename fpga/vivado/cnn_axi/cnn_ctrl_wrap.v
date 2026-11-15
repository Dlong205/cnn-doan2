// Thin Verilog wrapper so the IP integrator block design can reference
// cnn_ctrl (which is SystemVerilog; BD module reference requires Verilog/VHDL).
module cnn_ctrl_wrap (
  input  wire        clk,
  input  wire        rst_n,
  output wire        bram_en,
  output wire [3:0]  bram_we,
  output wire [31:0] bram_addr,
  output wire [31:0] bram_din,
  input  wire [31:0] bram_dout,
  output wire [3:0]  led
);

  cnn_ctrl u (
    .clk        (clk),
    .rst_n      (rst_n),
    .bram_en    (bram_en),
    .bram_we    (bram_we),
    .bram_addr  (bram_addr),
    .bram_din   (bram_din),
    .bram_dout  (bram_dout),
    .led        (led)
  );

endmodule
