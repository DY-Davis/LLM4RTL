module comb(input [7:0] a, b, input sel, output [7:0] y);
wire [7:0] operand = sel ? b : ~b;
assign y = a + operand + !sel;
endmodule
