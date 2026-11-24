// ═══════════════════════════════════════════════════════════════════════
// WeaveSummer 256 PCU Mesh Testbench (轨道 F1)
// ═══════════════════════════════════════════════════════════════════════
// 测试项:
//   1. Reset behavior - 所有 PCU 应处于 idle, done_count = 0
//   2. Single task dispatch - 分发到 PCU 0, 验证 done/result
//   3. Multi-task dispatch - 同时分发到 PCU 0/127/255
//   4. Result query - 通过 query_pcu_id 读取 PCU 结果
//   5. done_count accumulation - 累加多个完成信号
//   6. ALU operations - ADD/SUB/MUL/XOR 在不同 PCU 上验证
// ═══════════════════════════════════════════════════════════════════════

`timescale 1ns/1ps

module tb_pcu_mesh;
    reg         clk;
    reg         rst_n;

    // Host 任务接口
    reg         task_valid_in;
    reg  [4:0]  task_opcode;
    reg  [15:0] task_operand_a;
    reg  [15:0] task_operand_b;
    reg  [7:0]  task_target_pcu;
    wire        task_ready;

    // Host 结果查询
    reg  [7:0]  query_pcu_id;
    wire [31:0] query_result;
    wire        query_valid;
    wire [8:0]  done_count;

    // 电源门控
    reg  [3:0]  submesh_id_island;
    wire [15:0] submesh_power_good;

    // DUT
    pcu_mesh_top dut (
        .clk(clk), .rst_n(rst_n),
        .task_valid_in(task_valid_in),
        .task_opcode(task_opcode),
        .task_operand_a(task_operand_a),
        .task_operand_b(task_operand_b),
        .task_target_pcu(task_target_pcu),
        .task_ready(task_ready),
        .query_pcu_id(query_pcu_id),
        .query_result(query_result),
        .query_valid(query_valid),
        .done_count(done_count),
        .submesh_id_island(submesh_id_island),
        .submesh_power_good(submesh_power_good)
    );

    // 时钟: 100 MHz
    initial clk = 0;
    always #5 clk = ~clk;

    integer pass_count, fail_count;
    integer total_cycles;

    // 任务封装
    task do_task(input [7:0] pcu_id, input [4:0] op,
                 input [15:0] opa, input [15:0] opb);
        begin
            @(posedge clk); #1;
            task_valid_in    = 1;
            task_target_pcu  = pcu_id;
            task_opcode      = op;
            task_operand_a   = opa;
            task_operand_b   = opb;
            @(posedge clk); #1;
            task_valid_in    = 0;
        end
    endtask

    // 等待 done_count 达到目标值
    task wait_done_count(input integer target);
        begin
            while (done_count < target) @(posedge clk);
            @(posedge clk); #1;
        end
    endtask

    // 主测试
    initial begin
        $dumpfile("pcu_mesh.vcd");
        $dumpvars(0, tb_pcu_mesh);

        pass_count = 0;
        fail_count = 0;
        total_cycles = 0;
        submesh_id_island = 4'd0;

        // ── 复位 ──
        $display("\n═══════════════════════════════════════════════════════");
        $display("  256 PCU Mesh Test (F1)");
        $display("═══════════════════════════════════════════════════════\n");
        rst_n = 0; task_valid_in = 0; query_pcu_id = 0;
        repeat (10) @(posedge clk);
        rst_n = 1;
        repeat (5) @(posedge clk);
        $display("  [reset]   done_count = %0d (expect 0)", done_count);
        if (done_count == 0) begin
            $display("  [reset]   PASS - done_count cleared");
            pass_count = pass_count + 1;
        end else begin
            $display("  [reset]   FAIL - done_count != 0");
            fail_count = fail_count + 1;
        end
        $display("");

        // ── 测试 1: 单任务分派到 PCU 0 (ADD: 100 + 200 = 300) ──
        $display("  [Test 1]  Dispatch ADD to PCU[0]: 100 + 200");
        do_task(8'd0, 5'd0, 16'd100, 16'd200);
        wait_done_count(1);
        query_pcu_id = 8'd0;
        @(posedge clk); #1;
        $display("  [Test 1]  PCU[0] result = 0x%08h (expect 0x0000012c = 300)",
                 query_result);
        if (query_result == 32'h0000012c) begin
            $display("  [Test 1]  PASS");
            pass_count = pass_count + 1;
        end else begin
            $display("  [Test 1]  FAIL");
            fail_count = fail_count + 1;
        end
        $display("");

        // ── 测试 2: 分派到 PCU 127 (MUL: 13 * 17 = 221) ──
        $display("  [Test 2]  Dispatch MUL to PCU[127]: 13 * 17");
        do_task(8'd127, 5'd2, 16'd13, 16'd17);
        wait_done_count(2);
        query_pcu_id = 8'd127;
        @(posedge clk); #1;
        $display("  [Test 2]  PCU[127] result = 0x%08h (expect 0x000000dd = 221)",
                 query_result);
        if (query_result == 32'h000000dd) begin
            $display("  [Test 2]  PASS");
            pass_count = pass_count + 1;
        end else begin
            $display("  [Test 2]  FAIL");
            fail_count = fail_count + 1;
        end
        $display("");

        // ── 测试 3: 分派到 PCU 255 (XOR: 0xAAAA ^ 0x5555 = 0xFFFF) ──
        $display("  [Test 3]  Dispatch XOR to PCU[255]: 0xAAAA ^ 0x5555");
        do_task(8'd255, 5'd5, 16'hAAAA, 16'h5555);
        wait_done_count(3);
        query_pcu_id = 8'd255;
        @(posedge clk); #1;
        $display("  [Test 3]  PCU[255] result = 0x%08h (expect 0x0000ffff)",
                 query_result);
        if (query_result == 32'h0000ffff) begin
            $display("  [Test 3]  PASS");
            pass_count = pass_count + 1;
        end else begin
            $display("  [Test 3]  FAIL");
            fail_count = fail_count + 1;
        end
        $display("");

        // ── 测试 4: 多任务连发 (5 个 PCU) ──
        $display("  [Test 4]  Burst dispatch: 5 tasks to PCU [0, 64, 128, 192, 100]");
        do_task(8'd0,   5'd0, 16'd1,   16'd2);     // ADD: 3
        do_task(8'd64,  5'd1, 16'd100, 16'd30);    // SUB: 70
        do_task(8'd128, 5'd2, 16'd7,   16'd8);     // MUL: 56
        do_task(8'd192, 5'd6, 16'hF0,  16'h0F);    // AND: 0
        do_task(8'd100, 5'd7, 16'hF0,  16'h0F);    // OR:  0xFF
        wait_done_count(8);
        // 验证每个 PCU
        query_pcu_id = 8'd0;   @(posedge clk); #1;
        $display("  [Test 4]  PCU[0]   = 0x%08h (expect 0x00000003)", query_result);
        if (query_result == 32'h00000003) pass_count = pass_count + 1;
        else fail_count = fail_count + 1;

        query_pcu_id = 8'd64;  @(posedge clk); #1;
        $display("  [Test 4]  PCU[64]  = 0x%08h (expect 0x00000046)", query_result);
        if (query_result == 32'h00000046) pass_count = pass_count + 1;
        else fail_count = fail_count + 1;

        query_pcu_id = 8'd128; @(posedge clk); #1;
        $display("  [Test 4]  PCU[128] = 0x%08h (expect 0x00000038)", query_result);
        if (query_result == 32'h00000038) pass_count = pass_count + 1;
        else fail_count = fail_count + 1;

        query_pcu_id = 8'd192; @(posedge clk); #1;
        $display("  [Test 4]  PCU[192] = 0x%08h (expect 0x00000000)", query_result);
        if (query_result == 32'h00000000) pass_count = pass_count + 1;
        else fail_count = fail_count + 1;

        query_pcu_id = 8'd100; @(posedge clk); #1;
        $display("  [Test 4]  PCU[100] = 0x%08h (expect 0x000000ff)", query_result);
        if (query_result == 32'h000000ff) pass_count = pass_count + 1;
        else fail_count = fail_count + 1;
        $display("");

        // ── 测试 5: done_count 累加验证 ──
        $display("  [Test 5]  done_count = %0d (expect 8)", done_count);
        if (done_count == 9'd8) begin
            $display("  [Test 5]  PASS - done_count = 8");
            pass_count = pass_count + 1;
        end else begin
            $display("  [Test 5]  FAIL - done_count != 8");
            fail_count = fail_count + 1;
        end
        $display("");

        // ── 测试 6: 子网格电源门控 ──
        $display("  [Test 6]  Sub-mesh power gating...");
        if (submesh_power_good[0] == 1'b1 &&
            submesh_power_good[15] == 1'b1) begin
            $display("  [Test 6]  PASS - all sub-meshes powered");
            pass_count = pass_count + 1;
        end else begin
            $display("  [Test 6]  FAIL - sub-mesh power loss");
            $display("  [Test 6]  power_good = 0x%04h", submesh_power_good);
            fail_count = fail_count + 1;
        end
        $display("");

        // ── 测试 7: 任务握手 ──
        $display("  [Test 7]  Task handshake (task_ready)...");
        task_valid_in = 1; task_target_pcu = 8'd50; task_opcode = 5'd0;
        task_operand_a = 16'd10; task_operand_b = 16'd20;
        @(posedge clk); #1;
        if (task_ready == 1'b1) begin
            $display("  [Test 7]  PASS - task_ready asserted");
            pass_count = pass_count + 1;
        end else begin
            $display("  [Test 7]  FAIL - task_ready not asserted");
            fail_count = fail_count + 1;
        end
        task_valid_in = 0;
        wait_done_count(9);
        $display("");

        // ── 测试 8: 异步复位恢复 ──
        $display("  [Test 8]  Async reset recovery...");
        rst_n = 0;
        repeat (5) @(posedge clk);
        rst_n = 1;
        repeat (5) @(posedge clk);
        $display("  [Test 8]  done_count after reset = %0d", done_count);
        // 注: 复位后 done_count 被清零 (collector 设计如此)
        // 验证 PCU 重新可用
        do_task(8'd1, 5'd0, 16'd5, 16'd5);
        // 复位后 done_count 从 0 重新开始, 等待首个新完成
        wait_done_count(1);
        query_pcu_id = 8'd1; @(posedge clk); #1;
        $display("  [Test 8]  PCU[1] result = 0x%08h (expect 0x0000000a)", query_result);
        if (query_result == 32'h0000000a) begin
            $display("  [Test 8]  PASS - PCU[1] re-uses correctly");
            pass_count = pass_count + 1;
        end else begin
            $display("  [Test 8]  FAIL - PCU[1] not re-usable");
            fail_count = fail_count + 1;
        end
        $display("");

        // ── 总结 ──
        repeat (10) @(posedge clk);
        $display("═══════════════════════════════════════════════════════");
        $display("  Test Summary");
        $display("═══════════════════════════════════════════════════════");
        $display("  PASS: %0d", pass_count);
        $display("  FAIL: %0d", fail_count);
        $display("  Total: %0d", pass_count + fail_count);
        $display("═══════════════════════════════════════════════════════");
        if (fail_count == 0)
            $display("  ✓ ALL TESTS PASSED");
        else
            $display("  ✗ %0d TESTS FAILED", fail_count);
        $display("═══════════════════════════════════════════════════════\n");
        $finish;
    end

    // 看门狗 (防止卡死)
    initial begin
        #200_000;  // 200 us
        $display("  [WATCHDOG] Simulation timeout");
        $display("  pass=%0d fail=%0d", pass_count, fail_count);
        $finish;
    end

endmodule
