`timescale 1ps/1ps
module tb;
    reg clk=0, rst=1, valid=0;
    reg [7:0] a=0, b=0;
    reg [15:0] c=0;
    wire [16:0] result;
    reg [16:0] expected=0;
    reg [31:0] state=32'h11edbeef;
    integer half, tick, completed=0;
    mac dut(.*);
    initial begin
        if (!$value$plusargs("period_ps=%d", half)) $fatal(1, "missing period");
        half=half/2;
        repeat (4) begin #half clk=1; #half clk=0; end
        rst=0;
        if ($test$plusargs("gate")) begin
            $dumpfile("activity.vcd");
            $dumpvars(0,dut);
        end
        for (tick=0; tick<256; tick=tick+1) begin
            state = state*1664525+1013904223;
            {a,b,c} = state;
            valid = (tick%4 != 3);
            if (valid) begin
                expected = a*b+c;
                completed = completed+1;
            end
            #half clk=1;
            #1;
            if (result !== expected) $fatal(1, "wrong MAC at cycle %0d", tick);
            #(half-1) clk=0;
        end
        $display("RTL_EVAL {\"pass\":true,\"workload\":\"mac-11edbeef\",\"cycles\":256,\"completed\":%0d}",completed);
        $finish;
    end
endmodule
