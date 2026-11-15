package cnn_math_pkg;

  function automatic logic signed [31:0] requant(
    input logic signed [31:0] acc,
    input logic signed [31:0] multiplier,
    input int unsigned shift
  );
    logic signed [63:0] product;
    logic signed [63:0] rounded;
    product = $signed(acc) * $signed(multiplier);
    if (shift == 0) begin
      rounded = product;
    end else begin
      rounded = (product + (64'sd1 <<< (shift - 1))) >>> shift;
    end
    if (rounded > 64'sd127) begin
      requant = 32'sd127;
    end else if (rounded < -64'sd128) begin
      requant = -32'sd128;
    end else begin
      requant = rounded[31:0];
    end
  endfunction

  function automatic logic signed [7:0] relu_requant(
    input logic signed [31:0] acc,
    input logic signed [31:0] multiplier,
    input int unsigned shift
  );
    logic signed [31:0] value;
    value = requant(acc, multiplier, shift);
    if (value < 0) begin
      relu_requant = 8'sd0;
    end else if (value > 127) begin
      relu_requant = 8'sd127;
    end else begin
      relu_requant = value[7:0];
    end
  endfunction

endpackage
