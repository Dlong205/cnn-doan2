module feat_ram #(
  parameter int DEPTH  = 3600,
  parameter int ADDR_W = 12
) (
  input  logic                  clk,
  input  logic                  we,
  input  logic [ADDR_W-1:0]     waddr,
  input  logic signed [7:0]     wdata,
  input  logic [ADDR_W-1:0]     raddr,
  output logic signed [7:0]     rdata
);

  (* ram_style = "block" *) logic signed [7:0] mem [0:DEPTH-1];

  always_ff @(posedge clk) begin
    if (we) begin
      mem[waddr] <= wdata;
    end
    rdata <= mem[raddr];
  end

endmodule
