module mac (
    input logic clk, rst, valid,
    input logic [7:0] a, b,
    input logic [15:0] c,
    output logic [16:0] result
);
    always_ff @(posedge clk) begin
        if (rst) result <= '0;
        else if (valid) result <= a * b + c;
    end
endmodule
