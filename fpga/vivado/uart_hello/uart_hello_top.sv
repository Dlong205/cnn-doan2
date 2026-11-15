module uart_hello_top #(
  parameter int NPINS = 56
) (
  input  logic             clk,
  input  logic             rst_n,
  output wire  [NPINS-1:0] txd_od,
  output wire  [3:0]       led
);
  // Quet lan luot moi chan GPIO tren J24/J25, moi chan gui 1 goi header
  // "OV26" + width=176 + height=144 + count=chi_muc_chan (open-drain).
  logic [26:0] wait_cnt = '0;
  logic [3:0]  idx = '0;
  logic [5:0]  pin_sel = '0;
  logic        sending = 1'b0;
  logic        start = 1'b0;
  logic [7:0]  data = '0;
  wire         busy;
  wire         tx_int;

  function automatic logic [7:0] hdr(input logic [3:0] i);
    case (i)
      4'd0: return 8'h4f; // O
      4'd1: return 8'h56; // V
      4'd2: return 8'h32; // 2
      4'd3: return 8'h36; // 6
      4'd4: return 8'd176; 4'd5: return 8'd0;
      4'd6: return 8'd144; 4'd7: return 8'd0;
      4'd8: return {2'b00, pin_sel}; // count = chi muc chan (0..57)
      default: return 8'd0;
    endcase
  endfunction

  uart_tx #(.CLKS_PER_BIT(434)) u_tx (
    .clk(clk), .rst_n(rst_n), .start(start), .data(data),
    .tx(tx_int), .busy(busy)
  );

  genvar gi;
  generate
    for (gi = 0; gi < NPINS; gi = gi + 1) begin : od
      assign txd_od[gi] = (pin_sel == gi && !tx_int) ? 1'b0 : 1'bz;
    end
  endgenerate

  always_ff @(posedge clk or negedge rst_n) begin
    if (!rst_n) begin
      idx <= '0; pin_sel <= '0; sending <= 1'b0; start <= 1'b0;
      data <= '0; wait_cnt <= '0;
    end else begin
      start <= 1'b0;
      if (!sending) begin
        if (wait_cnt == 27'd1000000) begin // 20 ms giua cac goi
          wait_cnt <= '0;
          sending <= 1'b1;
          idx <= '0;
          data <= hdr(4'd0);
          start <= 1'b1;
        end else begin
          wait_cnt <= wait_cnt + 1'b1;
        end
      end else if (!busy && !start) begin
        if (idx == 4'd9) begin
          sending <= 1'b0;
          pin_sel <= (pin_sel == NPINS - 1) ? 6'd0 : pin_sel + 6'd1;
        end else begin
          idx <= idx + 1'b1;
          data <= hdr(idx + 1'b1);
          start <= 1'b1;
        end
      end
    end
  end

  assign led = pin_sel[3:0];
endmodule
