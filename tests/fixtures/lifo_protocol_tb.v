`timescale 1ps/1ps
module tb;
    reg clk = 0, Rst = 1, EN = 1, RW = 0;
    reg [3:0] dataIn = 0;
    reg __sample = 0, __done = 0, __valid_data = 0;
    wire EMPTY, FULL;
    wire [3:0] dataOut;
    LIFObuffer dut(.dataIn(dataIn), .RW(RW), .EN(EN), .Rst(Rst), .clk(clk),
                   .EMPTY(EMPTY), .FULL(FULL), .dataOut(dataOut));

    task tick;
        begin
            #5 clk = 1;
            #5 clk = 0;
        end
    endtask

    task drive(input enable, reset, read_op, input [3:0] value, input data_valid);
        begin
            EN = enable;
            Rst = reset;
            RW = read_op;
            dataIn = value;
            __valid_data = data_valid;
            #5 clk = 1;
            #1 __sample = 1;
            #1 __sample = 0;
            #3 clk = 0;
        end
    endtask

    initial begin
        $dumpfile("__VCD__");
        $dumpvars(0, tb);
        repeat (2) tick;
        drive(1, 0, 0, 4'h9, 0);
        drive(1, 0, 1, 0, 1);
        drive(1, 0, 1, 0, 0);
        drive(0, 0, 0, 4'hf, 0);
        drive(1, 0, 1, 0, 0);
        drive(1, 0, 0, 4'h1, 0);
        drive(1, 0, 0, 4'h2, 0);
        drive(1, 0, 0, 4'h3, 0);
        drive(1, 0, 0, 4'h4, 0);
        drive(1, 0, 0, 4'hf, 0);
        drive(1, 0, 1, 0, 1);
        drive(0, 0, 1, 0, 1);
        drive(0, 1, 0, 0, 1);
        drive(1, 0, 1, 0, 1);
        drive(1, 0, 1, 0, 1);
        drive(1, 0, 1, 0, 1);
        __done = 1;
        #1 $finish;
    end
endmodule
