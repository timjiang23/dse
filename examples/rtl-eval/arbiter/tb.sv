`timescale 1ps/1ps
module tb;
    reg clk=0, rst=1, available=0;
    reg [3:0] req=0;
    wire [3:0] grant;
    reg [31:0] state=32'h51dce711, trace=0;
    integer head[0:3], tail[0:3], missed[0:3], arrivals[0:3][0:255];
    integer hist[0:1024];
    integer half, i, j, tick=0, total=0, done=0, worst=0, latency, n=0, p99=0;
    arbiter dut(.*);
    initial begin
        if (!$value$plusargs("period_ps=%d", half)) $fatal(1, "missing period");
        half=half/2;
        for (i=0; i<4; i=i+1) begin
            head[i]=0; tail[i]=0; missed[i]=0;
        end
        for (i=0; i<=1024; i=i+1) hist[i]=0;
        repeat (4) begin #half clk=1; #half clk=0; end
        rst=0;
        if ($test$plusargs("gate")) begin
            $dumpfile("activity.vcd");
            $dumpvars(0,dut);
        end
        // External arrivals and downstream stalls are independent of the DUT.
        // Dequeue only when granted. Include the drain in the activity window.
        while (tick<256 || done<total) begin
            if (tick>=1024) $fatal(1, "drain timeout");
            state=state*1664525+1013904223;
            available=(state[31:29]!=0);
            for (i=0; i<4; i=i+1) begin
                if (tick<256 && state[4*i+8+:4] < ((tick%32<10) ? 8 : 2)) begin
                    arrivals[i][tail[i]]=tick;
                    tail[i]=tail[i]+1;
                    total=total+1;
                end
                req[i]=(head[i]<tail[i]);
            end
            #half;
            if (^grant===1'bx || (grant & ~req)!=0 || (!available && grant!=0)
                || (grant & (grant-1))!=0) $fatal(1, "illegal grant at %0d",tick);
            trace=trace*33+grant;
            for (j=0; j<4; j=j+1) begin
                if (grant[j]) begin
                    latency=tick-arrivals[j][head[j]]+1;
                    hist[latency]=hist[latency]+1;
                    head[j]=head[j]+1;
                    done=done+1;
                    missed[j]=0;
                end else if (available && req[j]) begin
                    missed[j]=missed[j]+1;
                    if (missed[j]>worst) worst=missed[j];
                end
            end
            clk=1; #half clk=0;
            tick=tick+1;
        end
        for (i=1; i<=tick; i=i+1) begin
            n=n+hist[i];
            if (p99==0 && 100*n>=99*done) p99=i;
        end
        $display("RTL_EVAL {\"pass\":true,\"workload\":\"arb-51dce711\",\"cycles\":%0d,\"completed\":%0d,\"trace\":\"%08h\",\"metrics\":{\"p99_cycles\":%0d,\"max_missed\":%0d}}",tick,done,trace,p99,worst);
        $finish;
    end
endmodule
