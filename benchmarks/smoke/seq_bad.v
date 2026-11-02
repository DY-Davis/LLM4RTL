module seq(input clk, rst_n, en, input [7:0] a, b, output reg [7:0] y);
reg [7:0] delayed;
always @(posedge clk) begin
  if (!rst_n) begin y <= 0; delayed <= 0; end
  else if (en) begin delayed <= a + b; y <= delayed; end
end
endmodule
