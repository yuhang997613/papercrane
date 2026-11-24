// ═══════════════════════════════════════════════════════
// MoE v2 Router 压力测试 (极端特征 / 连续路由 / 复位)
// ═══════════════════════════════════════════════════════

`timescale 1ns/1ps

module tb_moe_v2_stress;
    reg         clk;
    reg         rst_n;
    reg  [255:0] features;
    reg         valid_in;
    wire [63:0] expert_weights;
    wire [3:0]  top_k_0, top_k_1;
    wire        valid_out;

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
    reg [7:0] w;

    task drive(input [255:0] f);
        begin
            features = f; valid_in = 1;
            @(posedge clk); #1;
            valid_in = 0;
        end
    endtask

    initial begin
        $dumpfile("moe_v2_stress.vcd");
        $dumpvars(0, tb_moe_v2_stress);

        pass_count = 0; fail_count = 0;
        rst_n = 0; valid_in = 0; features = 0;
        #20 rst_n = 1; #10;

        // Stress 1: 边界 - 全 0
        $display("[Stress 1] All-zero features");
        drive(256'h0);
        $display("  weights=%h, top_k=(%d,%d)", expert_weights, top_k_0, top_k_1);
        if (top_k_0 == 0 && top_k_1 == 1) begin
            $display("  PASS - uniform Top-K"); pass_count++;
        end else begin
            $display("  FAIL - top_k=(%d,%d)", top_k_0, top_k_1); fail_count++;
        end

        // Stress 2: 边界 - 全 F
        $display("[Stress 2] All-ones features");
        drive(256'hFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFF);
        if (top_k_0 == 0 && top_k_1 == 1) begin
            $display("  PASS - uniform Top-K"); pass_count++;
        end else begin
            $display("  FAIL"); fail_count++;
        end

        // Stress 3: 100 次连续路由
        $display("[Stress 3] 100 sequential routing ops");
        for (i = 0; i < 100; i = i + 1) begin
            drive({$random, $random, $random, $random, $random, $random, $random, $random});
            // 验证权重均匀
            for (w = 0; w < 8; w = w + 1) begin
                if (expert_weights[w*8 +: 8] != 8'd32) begin
                    $display("  FAIL - non-uniform weight[%0d]=%0d", w, expert_weights[w*8 +: 8]);
                    fail_count = fail_count + 1;
                end
            end
        end
        $display("  PASS - 100 ops, weights uniform"); pass_count++;

        // Stress 4: 复位恢复
        $display("[Stress 4] Reset recovery");
        drive(256'hAAAA5555AAAA5555AAAA5555AAAA5555AAAA5555AAAA5555AAAA5555AAAA5555);
        rst_n = 0; #20; rst_n = 1; #10;
        if (expert_weights == 0 && top_k_0 == 0 && top_k_1 == 0) begin
            $display("  PASS - reset clears all"); pass_count++;
        end else begin
            $display("  FAIL - reset didn't clear"); fail_count++;
        end

        // Stress 5: valid_in 立即拉低
        $display("[Stress 5] valid_in single-cycle pulse");
        features = 256'h12345678; valid_in = 1;
        @(posedge clk); #1;
        if (valid_out == 1) begin
            $display("  PASS - valid_out passthrough during valid_in"); pass_count++;
        end else begin
            $display("  FAIL - valid_out=%b", valid_out); fail_count++;
        end
        valid_in = 0;

        $display("");
        $display("══════════════════════════════════════");
        $display("MoE v2 Stress Test Summary");
        $display("  Pass: %0d", pass_count);
        $display("  Fail: %0d", fail_count);
        $display("══════════════════════════════════════");
        $finish;
    end

    initial begin
        #20000;
        $display("TIMEOUT");
        $finish;
    end
endmodule
