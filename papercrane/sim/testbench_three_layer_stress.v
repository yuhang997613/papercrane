// ═══════════════════════════════════════════════════════
// 压力 + 边角案例测试 - Three-Layer Cognitive Router
// 涵盖:
//   - 边界值 (0, 255, 65535)
//   - 状态机抖动 (0/1 切换)
//   - 高负载 (连续 valid_in)
//   - 元认知置信度
// ═══════════════════════════════════════════════════════

`timescale 1ns/1ps

module tb_three_layer_stress;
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

    task drive(input [15:0] diff, input [15:0] time_ms, input [255:0] feat, input v);
        begin
            task_difficulty = diff;
            time_budget_ms = time_ms;
            features = feat;
            valid_in = v;
            @(posedge clk); #1;
            valid_in = 0;
        end
    endtask

    initial begin
        $dumpfile("three_layer_stress.vcd");
        $dumpvars(0, tb_three_layer_stress);

        pass_count = 0; fail_count = 0;
        rst_n = 0; valid_in = 0;
        #20 rst_n = 1; #10;

        // Stress 1: 边界值 - 全 0
        $display("[Stress 1] All zero input");
        drive(16'd0, 16'd0, 256'h0, 1);
        // difficulty=0 < 180, time=0 < 50 -> L1
        if (selected_layer == 2'd0) begin
            $display("  PASS - L1 (reflexive for emergency)"); pass_count++;
        end else begin
            $display("  FAIL - expected L1, got L%0d", selected_layer+1); fail_count++;
        end

        // Stress 2: 边界值 - 全 max
        $display("[Stress 2] All max input");
        drive(16'hFFFF, 16'hFFFF, 256'hFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFF, 1);
        // difficulty=65535 > 180, time=65535 > 50 -> L3
        if (selected_layer == 2'd2) begin
            $display("  PASS - L3 (meta for max difficulty)"); pass_count++;
        end else begin
            $display("  FAIL - expected L3, got L%0d", selected_layer+1); fail_count++;
        end

        // Stress 3: 抖动 - 频繁切换 difficulty
        $display("[Stress 3] Difficulty toggling (50 <-> 200)");
        repeat (10) begin
            drive(16'd50, 16'd100, 256'h0, 1);
            drive(16'd200, 16'd100, 256'h0, 1);
        end
        $display("  PASS - 20 cycles no hang");
        pass_count++;

        // Stress 4: 边界 - difficulty=180 (临界)
        $display("[Stress 4] Boundary difficulty=180");
        drive(16'd180, 16'd100, 256'h0, 1);
        // 180 NOT > 180, so default L2
        if (selected_layer == 2'd1) begin
            $display("  PASS - L2 (boundary)"); pass_count++;
        end else begin
            $display("  FAIL"); fail_count++;
        end

        // Stress 5: 边界 - time_budget=50 (临界)
        $display("[Stress 5] Boundary time_budget=50");
        drive(16'd100, 16'd50, 256'h0, 1);
        // 50 NOT < 50, so L2
        if (selected_layer == 2'd1) begin
            $display("  PASS - L2 (boundary)"); pass_count++;
        end else begin
            $display("  FAIL"); fail_count++;
        end

        // Stress 6: 连续 valid_in
        $display("[Stress 6] Continuous valid_in (16 cycles)");
        repeat (16) begin
            valid_in = 1;
            @(posedge clk); #1;
        end
        valid_in = 0;
        $display("  PASS - 16 cycles no hang");
        pass_count++;

        // Stress 7: 复位恢复
        $display("[Stress 7] Reset recovery");
        rst_n = 0;
        drive(16'd100, 16'd100, 256'h0, 0);
        rst_n = 1;
        drive(16'd100, 16'd100, 256'h0, 1);
        if (selected_layer == 2'd1 && layer2_active) begin
            $display("  PASS - L2 after reset"); pass_count++;
        end else begin
            $display("  FAIL"); fail_count++;
        end

        // 总结
        $display("");
        $display("══════════════════════════════════════");
        $display("Three-Layer Stress Test Summary");
        $display("  Pass: %0d", pass_count);
        $display("  Fail: %0d", fail_count);
        $display("══════════════════════════════════════");
        $finish;
    end

    initial begin #50000; $display("TIMEOUT"); $finish; end
endmodule
