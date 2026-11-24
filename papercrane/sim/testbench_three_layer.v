// ═══════════════════════════════════════════════════════
// Three-Layer Cognitive Router Testbench
// 验证: L1/L2/L3 自适应选择 (基于任务难度和时间预算)
// ═══════════════════════════════════════════════════════

`timescale 1ns/1ps

module tb_three_layer_cog_router;
    reg         clk;
    reg         rst_n;
    reg  [255:0] features;
    reg  [15:0]  task_difficulty;
    reg  [15:0]  time_budget_ms;
    reg          valid_in;
    wire [1:0]   selected_layer;
    wire         layer1_active, layer2_active, layer3_active;
    wire [7:0]   confidence;
    wire         valid_out;

    three_layer_cog_router dut (
        .clk(clk), .rst_n(rst_n),
        .features(features), .task_difficulty(task_difficulty),
        .time_budget_ms(time_budget_ms), .valid_in(valid_in),
        .selected_layer(selected_layer),
        .layer1_active(layer1_active),
        .layer2_active(layer2_active),
        .layer3_active(layer3_active),
        .confidence(confidence),
        .valid_out(valid_out)
    );

    initial clk = 0;
    always #5 clk = ~clk;

    integer pass_count, fail_count;
    initial begin
        $dumpfile("three_layer.vcd");
        $dumpvars(0, tb_three_layer_cog_router);

        pass_count = 0; fail_count = 0;
        rst_n = 0; valid_in = 0;
        features = 0; task_difficulty = 0; time_budget_ms = 0;
        #20 rst_n = 1; #10;

        // Test 1: 低难度 + 长预算 -> L2 默认
        $display("[Test 1] Low difficulty, long time -> L2 default");
        task_difficulty = 16'd100;   // 0.39
        time_budget_ms = 16'd100;    // 100ms
        valid_in = 1;
        @(posedge clk); #1;
        valid_in = 0;
        $display("  selected_layer=%d, layer1=%b, layer2=%b, layer3=%b",
                 selected_layer, layer1_active, layer2_active, layer3_active);
        if (selected_layer == 2'd1) begin
            $display("  PASS - L2 selected");
            pass_count = pass_count + 1;
        end else begin
            $display("  FAIL - expected L2");
            fail_count = fail_count + 1;
        end

        // Test 2: 高难度 + 短时间 -> L1 反射 (紧急高难度)
        $display("[Test 2] High difficulty, short time -> L1 reflexive");
        task_difficulty = 16'd200;   // 0.78 (> 0.7)
        time_budget_ms = 16'd30;     // < 50
        valid_in = 1;
        @(posedge clk); #1;
        valid_in = 0;
        $display("  selected_layer=%d, layer1=%b", selected_layer, layer1_active);
        if (selected_layer == 2'd0 && layer1_active) begin
            $display("  PASS");
            pass_count = pass_count + 1;
        end else begin
            $display("  FAIL");
            fail_count = fail_count + 1;
        end

        // Test 3: 高难度 + 长时间 -> L3 元认知
        $display("[Test 3] High difficulty, long time -> L3 meta");
        task_difficulty = 16'd200;
        time_budget_ms = 16'd100;
        valid_in = 1;
        @(posedge clk); #1;
        valid_in = 0;
        if (selected_layer == 2'd2 && layer3_active) begin
            $display("  PASS");
            pass_count = pass_count + 1;
        end else begin
            $display("  FAIL");
            fail_count = fail_count + 1;
        end

        // Test 3: 短时间 (低难度) -> L1
        $display("[Test 3] Short time, low difficulty -> L1");
        task_difficulty = 16'd50;
        time_budget_ms = 16'd20;
        valid_in = 1;
        @(posedge clk); #1;
        valid_in = 0;
        if (selected_layer == 2'd0) begin
            $display("  PASS");
            pass_count = pass_count + 1;
        end else begin
            $display("  FAIL");
            fail_count = fail_count + 1;
        end

        // Test 4: confidence 输出
        $display("[Test 4] confidence output");
        $display("  confidence=%d (expected 128)", confidence);
        if (confidence == 8'd128) begin
            $display("  PASS");
            pass_count = pass_count + 1;
        end else begin
            $display("  FAIL");
            fail_count = fail_count + 1;
        end

        $display("");
        $display("══════════════════════════════════════");
        $display("Three-Layer Test Summary: %0d/%0d", pass_count, pass_count+fail_count);
        $display("══════════════════════════════════════");
        $finish;
    end

    initial begin #5000; $display("TIMEOUT"); $finish; end
endmodule
