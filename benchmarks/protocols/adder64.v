`timescale 1ps/1ps
module tb;
    reg clk = 0, __sample = 0, __done = 0;
    integer i;
    reg rst_n = 0, i_en = 0;
    reg [63:0] adda = 0, addb = 0;
    wire o_en;
    wire [64:0] result;
    verified_adder_64bit dut(.*);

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
        for (i = 0; i < 24; i = i + 1) begin
            rst_n = i != 10;
            i_en = i < 4 || (i < 20 && i % 3 != 1);
            adda = (64'h1 << (16 * (1 + i % 4))) - 1;
            addb = i < 4 ? 1 : i;
            tick;
        end
        __done = 1;
        #1 $finish;
    end
endmodule
