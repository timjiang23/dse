module arbiter (
    input logic clk, rst, available,
    input logic [3:0] req,
    output logic [3:0] grant
);
    logic [1:0] first;
    logic [1:0] next_first;
    always_comb begin
        grant = '0;
        next_first = first;
        for (int i = 0; i < 4; i++) begin
            if (available && req[first + i[1:0]] && grant == 0) begin
                grant[first + i[1:0]] = 1'b1;
                next_first = first + i[1:0] + 2'd1;
            end
        end
    end
    always_ff @(posedge clk) begin
        if (rst) first <= '0;
        else first <= next_first;
    end
endmodule
