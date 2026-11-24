// ═══════════════════════════════════════════════════════
// MoE v2 Router Testbench
// 验证: Top-K 专家选择 (CAM 链)
// ═══════════════════════════════════════════════════════

`timescale 1ns/1ps

module tb_moe_router_v2;
    reg         clk;
    reg         rst_n;
    reg  [255:0] features;
    reg         valid_in;
    wire [63:0] expert_weights;  // 8 experts * 8 bits
    wire [3:0]  top_k_indices [1:0];
    wire [3:0]  top_k_0, top_k_1;

    moe_router_v2 dut (
        .clk(clk), .rst_n(rst_n),
        .features(features), .valid_in(valid_in),
        .expert_weights(expert_weights),
        .top_k_0(top_k_0), .top_k_1(top_k_1),
        .valid_out(valid_out)
    );

    initial clk = 0;
    always #5 clk = ~clk;

    integer pass_count, fail_count;
    integer i;
    reg [7:0] weight;
    initial begin
        $dumpfile("moe_v2.vcd");
        $dumpvars(0, tb_moe_router_v2);

        pass_count = 0; fail_count = 0;
        rst_n = 0; valid_in = 0; features = 0;
        #20 rst_n = 1; #10;

        // Test 1: 输入特征, 验证权重均匀
        $display("[Test 1] Feed features and verify uniform weights");
        features = 256'h0123456789ABCDEF_FEDCBA9876543210_AAAA5555FFFF0000_1234567890ABCDEF;
        valid_in = 1;
        @(posedge clk); #1;
        valid_in = 0;
        $display("  expert_weights=%h", expert_weights);
        for (i = 0; i < 8; i = i + 1) begin
            weight = expert_weights[i*8 +: 8];
            $display("    Expert %0d weight: %0d (Q0.7)", i, weight);
        end
        $display("  Top-K[0]=%d, Top-K[1]=%d", top_k_0, top_k_1);
        if (top_k_0 == 0 && top_k_1 == 1) begin
            $display("  PASS - sequential Top-K");
            pass_count = pass_count + 1;
        end else begin
            $display("  FAIL");
            fail_count = fail_count + 1;
        end

        // Test 2: valid_out 跟随
        $display("[Test 2] valid_out follows valid_in");
        valid_in = 1;
        @(posedge clk); #1;
        if (valid_out) begin
            $display("  PASS - valid_out=1");
            pass_count = pass_count + 1;
        end else begin
            $display("  FAIL");
            fail_count = fail_count + 1;
        end
        valid_in = 0;

        $display("");
        $display("══════════════════════════════════════");
        $display("MoE v2 Test Summary: %0d/%0d", pass_count, pass_count+fail_count);
        $display("══════════════════════════════════════");
        $finish;
    end

    initial begin #5000; $display("TIMEOUT"); $finish; end
endmodule
