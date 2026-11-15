module blink_top (
    input  wire       sys_clk,
    input  wire       sys_rst_n,
    output reg  [3:0] led_out
);

    reg [25:0] cnt;

    always @(posedge sys_clk or negedge sys_rst_n) begin
        if (!sys_rst_n) begin
            cnt     <= 26'd0;
            led_out <= 4'd0;
        end else begin
            cnt     <= cnt + 1'b1;
            led_out <= {cnt[25], cnt[24], cnt[23], cnt[22]};
        end
    end

endmodule
