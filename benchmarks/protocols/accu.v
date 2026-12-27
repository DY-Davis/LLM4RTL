`timescale 1ps/1ps
module tb;
    reg clk = 0, __sample = 0, __done = 0;
    integer i;
    reg rst_n = 0, valid_in = 0;
    reg [7:0] data_in = 0;
    wire valid_out;
    wire [9:0] data_out;
    verified_accu dut(.*);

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
            valid_in = i < 4 || (i > 6 && i % 3 != 0);
            data_in = i < 4 ? 255 : i * 17;
            tick;
        end
        __done = 1;
        #1 $finish;
    end
endmodule
