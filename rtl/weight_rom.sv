`ifndef WEIGHT_DIR
`define WEIGHT_DIR "models"
`endif

module weight_rom (
  input  logic                clk,
  input  logic [8:0]          conv_w_addr,
  output logic signed [7:0]   conv_w_data,
  input  logic [3:0]          conv_b_addr,
  output logic signed [31:0]  conv_b_data,
  input  logic [3:0]          fc_w_addr,
  output logic signed [7:0]   fc_w_data,
  input  logic [1:0]          fc_b_addr,
  output logic signed [31:0]  fc_b_data
);

  (* rom_style = "block" *) logic signed [7:0]  conv_w [0:323];
  (* rom_style = "distributed" *) logic signed [31:0] conv_b [0:11];
  (* rom_style = "block" *) logic signed [7:0]  fc_w   [0:15];

  initial begin
    $readmemh({`WEIGHT_DIR, "/conv1_w.mem"}, conv_w, 0, 35);
    $readmemh({`WEIGHT_DIR, "/conv2_w.mem"}, conv_w, 36, 323);
    $readmemh({`WEIGHT_DIR, "/conv1_b.mem"}, conv_b, 0, 3);
    $readmemh({`WEIGHT_DIR, "/conv2_b.mem"}, conv_b, 4, 11);
    $readmemh({`WEIGHT_DIR, "/fc_w.mem"}, fc_w, 0, 15);
  end

  always_ff @(posedge clk) begin
    conv_w_data <= conv_w[conv_w_addr];
    conv_b_data <= conv_b[conv_b_addr];
    fc_w_data   <= fc_w[fc_w_addr];
    fc_b_data   <= fc_b_addr[0] ? cnn_params_pkg::FC_BIAS1
                                : cnn_params_pkg::FC_BIAS0;
  end

endmodule
