module seq(input clk, rst_n, en, input [7:0] a, b, output reg [7:0] y);
wire [7:0] sum = a + b;
always @(posedge clk) begin
  if (!rst_n) y <= 0;
  else if (en) y <= sum;
end
endmodule
