module mac_unit (
  input  logic               clk,
  input  logic               rst_n,
  input  logic               clear,
  input  logic               load,
  input  logic               enable,
  input  logic signed [31:0] bias,
  input  logic signed [8:0]  a,
  input  logic signed [7:0]  b,
  output logic signed [31:0] acc
);

  logic signed [17:0] product;

  assign product = a * b;

  always_ff @(posedge clk or negedge rst_n) begin
    if (!rst_n) begin
      acc <= 32'sd0;
    end else if (clear) begin
      acc <= 32'sd0;
    end else if (enable) begin
      if (load) begin
        acc <= bias + {{14{product[17]}}, product};
      end else begin
        acc <= acc + {{14{product[17]}}, product};
      end
    end
  end

endmodule
