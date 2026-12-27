`timescale 1ps/1ps
module tb;
    reg clk = 0, __sample = 0, __done = 0;
    integer i;
    reg rst = 1, sign = 0, opn_valid = 0, res_ready = 0;
    reg [7:0] dividend = 0, divisor = 1;
    wire res_valid;
    wire [15:0] result;
    verified_radix2_div dut(.*);

    task tick;
        begin
            #5 clk = 1;
            #1 __sample = 1;
            #1 __sample = 0;
            #3 clk = 0;
        end
    endtask
    initial begin
        $dumpfile("__VCD__");
        $dumpvars(0, tb);
        repeat (2) begin #5 clk = 1; #5 clk = 0; end
        rst = 0;
        for (i = 0; i < 6; i = i + 1) begin
            sign = i >= 2;
            dividend = i[0] ? 8'hff : 8'h7f;
            case (i)
                0: divisor = 0;
                1: divisor = 1;
                2, 3: divisor = 8'hfd;
                default: divisor = 3;
            endcase
            res_ready = 0;
            opn_valid = 1;
            tick;
            opn_valid = 0;
            repeat (10) tick;
            res_ready = 1;
            tick;
        end
        opn_valid = 1;
        tick;
        opn_valid = 0;
        repeat (3) tick;
        rst = 1;
        tick;
        rst = 0;
        repeat (10) tick;
        __done = 1;
        #1 $finish;
    end
endmodule
