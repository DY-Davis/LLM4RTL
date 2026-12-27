module LIFObuffer (
    input [3:0] dataIn,
    input RW,
    input EN,
    input Rst,
    input clk,
    output reg EMPTY,
    output reg FULL,
    output reg [3:0] dataOut
);
    reg [3:0] stack_mem[0:3];
    reg [2:0] SP;
    wire [2:0] push_pointer = SP - 3'd1;
    wire [2:0] pop_pointer = SP + 3'd1;
    integer index;

    always @(posedge clk) begin
        if (EN) begin
            if (Rst) begin
                SP <= 3'd4;
                EMPTY <= 1'b1;
                dataOut <= 4'h0;
                for (index = 0; index < 4; index = index + 1)
                    stack_mem[index] <= 4'h0;
            end else begin
                FULL <= (SP == 3'd0);
                EMPTY <= (SP == 3'd4);
                dataOut <= 4'hx;
                if (!RW && SP != 3'd0) begin
                    stack_mem[push_pointer] <= dataIn;
                    SP <= push_pointer;
                    FULL <= (push_pointer == 3'd0);
                    EMPTY <= 1'b0;
                end else if (RW && SP != 3'd4) begin
                    dataOut <= stack_mem[SP];
                    stack_mem[SP] <= 4'h0;
                    SP <= pop_pointer;
                    FULL <= 1'b0;
                    EMPTY <= (pop_pointer == 3'd4);
                end
            end
        end
    end
endmodule
