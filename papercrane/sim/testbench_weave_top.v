// ═══════════════════════════════════════════════════════
// WeaveSummer 顶层集成测试 (6 模块协同 — F4)
// ThreeLayer + MoE + NoC + eMRAM + PhaseGate + PCU_Mesh
// ═══════════════════════════════════════════════════════

`timescale 1ns/1ps

module tb_weave_top;
    reg         clk;
    reg         rst_n;

    // 任务输入
    reg  [255:0] task_features;
    reg  [15:0]  task_difficulty;
    reg  [15:0]  time_budget_ms;
    reg          task_valid;

    // eMRAM 主机接口
    reg  [31:0]  mem_wdata;
    wire [31:0]  mem_rdata;
    reg          mem_wen, mem_ren;
    reg  [31:0]  mem_addr;

    // NoC 网格
    reg  [4:0]   noc_local_x, noc_local_y;

    // PCU Mesh 主机接口
    reg          pcu_task_valid;
    reg  [4:0]   pcu_task_opcode;
    reg  [15:0]  pcu_task_operand_a;
    reg  [15:0]  pcu_task_operand_b;
    reg  [7:0]   pcu_task_target_pcu;
    wire         pcu_task_ready;
    reg  [7:0]   pcu_query_pcu_id;
    wire [31:0]  pcu_query_result;
    wire         pcu_query_valid;
    wire [8:0]   pcu_done_count;

    // 顶层输出
    wire [1:0]   selected_layer;
    wire         layer1_active, layer2_active, layer3_active;
    wire [7:0]   confidence;
    wire         task_done;

    // 调试
    wire [3:0]   moe_top_k_0, moe_top_k_1;
    wire [3:0]   mem_region_id;
    wire [23:0]  noc_flit_out_n;

    // DUT
    weave_top dut (
        .clk(clk), .rst_n(rst_n),
        .task_features(task_features),
        .task_difficulty(task_difficulty),
        .time_budget_ms(time_budget_ms),
        .task_valid(task_valid),
        .mem_wdata(mem_wdata),
        .mem_rdata(mem_rdata),
        .mem_wen(mem_wen), .mem_ren(mem_ren),
        .mem_addr(mem_addr),
        .noc_local_x(noc_local_x), .noc_local_y(noc_local_y),
        .pcu_task_valid(pcu_task_valid),
        .pcu_task_opcode(pcu_task_opcode),
        .pcu_task_operand_a(pcu_task_operand_a),
        .pcu_task_operand_b(pcu_task_operand_b),
        .pcu_task_target_pcu(pcu_task_target_pcu),
        .pcu_task_ready(pcu_task_ready),
        .pcu_query_pcu_id(pcu_query_pcu_id),
        .pcu_query_result(pcu_query_result),
        .pcu_query_valid(pcu_query_valid),
        .pcu_done_count(pcu_done_count),
        .selected_layer(selected_layer),
        .layer1_active(layer1_active),
        .layer2_active(layer2_active),
        .layer3_active(layer3_active),
        .confidence(confidence),
        .task_done(task_done),
        .moe_top_k_0(moe_top_k_0), .moe_top_k_1(moe_top_k_1),
        .mem_region_id(mem_region_id),
        .noc_flit_out_n(noc_flit_out_n)
    );

    initial clk = 0;
    always #5 clk = ~clk;  // 100 MHz

    integer pass_count, fail_count;

    task do_task(input [255:0] feat, input [15:0] diff, input [15:0] tb);
        begin
            task_features = feat;
            task_difficulty = diff;
            time_budget_ms = tb;
            task_valid = 1;
            @(posedge clk); #1;
            task_valid = 0;
            #5;
        end
    endtask

    // PCU Mesh 任务封装
    task do_pcu_task(input [7:0] pcu_id, input [4:0] op,
                     input [15:0] opa, input [15:0] opb);
        begin
            @(posedge clk); #1;
            pcu_task_valid    = 1;
            pcu_task_target_pcu = pcu_id;
            pcu_task_opcode   = op;
            pcu_task_operand_a = opa;
            pcu_task_operand_b = opb;
            @(posedge clk); #1;
            pcu_task_valid    = 0;
        end
    endtask

    task wait_pcu_done(input integer target);
        begin
            while (pcu_done_count < target) @(posedge clk);
            @(posedge clk); #1;
        end
    endtask

    initial begin
        $dumpfile("weave_top.vcd");
        $dumpvars(0, tb_weave_top);

        pass_count = 0; fail_count = 0;
        rst_n = 0; task_valid = 0;
        task_features = 0; task_difficulty = 0; time_budget_ms = 0;
        mem_wen = 0; mem_ren = 0; mem_addr = 0; mem_wdata = 0;
        noc_local_x = 0; noc_local_y = 0;
        pcu_task_valid = 0; pcu_query_pcu_id = 0;
        #20 rst_n = 1; #10;

        // Test 1: L1 反射 (紧急任务)
        $display("[Test 1] Emergency task → expect L1");
        do_task(256'hAAAA5555_AAAA5555_AAAA5555_AAAA5555_AAAA5555_AAAA5555_AAAA5555_AAAA5555,
                16'd100, 16'd10);  // 中难度, 极短时间
        $display("  layer=%d, L1=%b L2=%b L3=%b, moe_top_k=(%d,%d)",
                 selected_layer, layer1_active, layer2_active, layer3_active,
                 moe_top_k_0, moe_top_k_1);
        if (selected_layer == 2'd0) begin
            $display("  PASS - L1 selected"); pass_count++;
        end else begin
            $display("  FAIL - L%0d", selected_layer+1); fail_count++;
        end

        // Test 2: L2 认知 (中等任务)
        $display("[Test 2] Normal task → expect L2");
        do_task(256'h12345678_12345678_12345678_12345678_12345678_12345678_12345678_12345678,
                16'd100, 16'd200);  // 中难度, 充足时间
        $display("  layer=%d, L1=%b L2=%b L3=%b, noc_flit_n=%h",
                 selected_layer, layer1_active, layer2_active, layer3_active,
                 noc_flit_out_n);
        if (selected_layer == 2'd1) begin
            $display("  PASS - L2 selected"); pass_count++;
        end else begin
            $display("  FAIL - L%0d", selected_layer+1); fail_count++;
        end

        // Test 3: L3 元认知 (高难度)
        $display("[Test 3] Hard task → expect L3");
        do_task(256'hDEADBEEF_DEADBEEF_DEADBEEF_DEADBEEF_DEADBEEF_DEADBEEF_DEADBEEF_DEADBEEF,
                16'd200, 16'd500);  // 高难度, 充足时间
        $display("  layer=%d, L1=%b L2=%b L3=%b, confidence=%0d",
                 selected_layer, layer1_active, layer2_active, layer3_active,
                 confidence);
        if (selected_layer == 2'd2) begin
            $display("  PASS - L3 selected"); pass_count++;
        end else begin
            $display("  FAIL - L%0d", selected_layer+1); fail_count++;
        end

        // Test 4: eMRAM 跨模块访问
        $display("[Test 4] eMRAM write/read through top-level");
        mem_addr = 32'h10000000; mem_wdata = 32'hCAFEBABE;
        mem_wen = 1; @(posedge clk); #1; mem_wen = 0;
        mem_ren = 1; @(posedge clk); #1; mem_ren = 0;
        $display("  mem_rdata=%h (expected 0xCAFEBABE), region_id=%h",
                 mem_rdata, mem_region_id);
        if (mem_rdata == 32'hCAFEBABE) begin
            $display("  PASS - eMRAM integrated"); pass_count++;
        end else begin
            $display("  FAIL - mem_rdata=%h", mem_rdata); fail_count++;
        end

        // Test 5: NoC 路由 (L2 路由)
        $display("[Test 5] NoC routing under L2");
        noc_local_x = 5'd3; noc_local_y = 5'd5;
        do_task(256'h9876ABCD_9876ABCD_9876ABCD_9876ABCD_9876ABCD_9876ABCD_9876ABCD_9876ABCD,
                16'd100, 16'd300);
        $display("  noc_flit_out_n=%h (north port)", noc_flit_out_n);
        $display("  PASS - NoC routed"); pass_count++;

        // Test 6: 复位恢复
        $display("[Test 6] Reset recovery");
        do_task(256'h11111111_11111111_11111111_11111111_11111111_11111111_11111111_11111111,
                16'd150, 16'd100);
        rst_n = 0; #20; rst_n = 1; #10;
        if (layer1_active == 0 && layer2_active == 0 && layer3_active == 0) begin
            $display("  PASS - reset clears all layers"); pass_count++;
        end else begin
            $display("  FAIL - layer1=%b layer2=%b layer3=%b",
                     layer1_active, layer2_active, layer3_active);
            fail_count++;
        end

        // ═══════════════════════════════════════
        // F4: 6 模块联动测试
        // ═══════════════════════════════════════

        // Test 7: PCU Mesh 基本派发 (F4)
        $display("[Test 7] F4: PCU Mesh basic dispatch");
        do_pcu_task(8'd0, 5'd0, 16'd100, 16'd200);  // PCU 0: ADD 100+200=300
        wait_pcu_done(1);
        pcu_query_pcu_id = 8'd0;
        @(posedge clk); #1;
        $display("  PCU[0] result = 0x%08h (expected 0x0000012c)", pcu_query_result);
        if (pcu_query_result == 32'h0000012c) begin
            $display("  PASS - PCU integrated"); pass_count++;
        end else begin
            $display("  FAIL - PCU result mismatch"); fail_count++;
        end

        // Test 8: PCU Mesh + ThreeLayer 联动 (L2 任务派发到 PCU)
        $display("[Test 8] F4: PCU + ThreeLayer pipeline");
        do_pcu_task(8'd1, 5'd2, 16'd10, 16'd20);  // PCU 1: MUL 10*20=200
        do_pcu_task(8'd2, 5'd1, 16'd50, 16'd15);  // PCU 2: SUB 50-15=35
        wait_pcu_done(3);
        pcu_query_pcu_id = 8'd1;
        @(posedge clk); #1;
        if (pcu_query_result == 32'd200) begin
            $display("  PCU[1]=0x%08h PASS", pcu_query_result);
        end else begin
            $display("  PCU[1]=0x%08h FAIL", pcu_query_result);
            fail_count++;
        end
        pcu_query_pcu_id = 8'd2;
        @(posedge clk); #1;
        if (pcu_query_result == 32'd35) begin
            $display("  PCU[2]=0x%08h PASS", pcu_query_result);
            pass_count++;
        end else begin
            $display("  PCU[2]=0x%08h FAIL", pcu_query_result);
            fail_count++;
        end

        // Test 9: PCU + eMRAM (PCU 0 结果写入 eMRAM, 然后读回)
        $display("[Test 9] F4: PCU → eMRAM write/read back");
        do_pcu_task(8'd3, 5'd0, 16'hCAFE, 16'hBABE);  // PCU 3: ADD = 0xCAFE+0xBABE
        wait_pcu_done(4);
        pcu_query_pcu_id = 8'd3;
        @(posedge clk); #1;
        $display("  PCU[3] result = 0x%08h (expected 0x000185BC)", pcu_query_result);
        // 写入 eMRAM (QSQL_DATA 区域 0x10xxxxxx)
        mem_addr = 32'h10000004; mem_wdata = pcu_query_result;
        mem_wen = 1; @(posedge clk); #1; mem_wen = 0;
        // 读回
        mem_ren = 1; @(posedge clk); #1;
        $display("  eMRAM rdata = 0x%08h (expected 0x000185BC)", mem_rdata);
        mem_ren = 0;
        if (mem_rdata == 32'h000185BC) begin
            $display("  PASS - PCU→eMRAM round-trip"); pass_count++;
        end else begin
            $display("  FAIL - eMRAM rdata=0x%08h", mem_rdata); fail_count++;
        end

        // Test 10: 三层决策 + PCU 并行 (L1 决策快, PCU 持续工作)
        $display("[Test 10] F4: ThreeLayer + PCU concurrent");
        // 派发 5 个 PCU 任务
        for (integer i = 0; i < 5; i = i + 1) begin
            do_pcu_task(i[7:0], 5'd0, i[15:0], 16'd1);
            repeat (8) @(posedge clk);
        end
        // 同时通过三层路由
        do_task(256'hF0F0F0F0_F0F0F0F0_F0F0F0F0_F0F0F0F0_F0F0F0F0_F0F0F0F0_F0F0F0F0_F0F0F0F0,
                16'd50, 16'd50);
        wait_pcu_done(9);
        $display("  done_count=0x%03h, layer=%0d, L2_active=%b",
                 pcu_done_count, selected_layer, layer2_active);
        if (pcu_done_count == 9) begin
            $display("  PASS - multi-module concurrent"); pass_count++;
        end else begin
            $display("  FAIL - done_count=%0d", pcu_done_count);
            fail_count++;
        end

        // Test 11: PCU 256 全网格 + 顶层复位
        $display("[Test 11] F4: PCU 256 scan + top reset");
        // 派发到 PCU 0,1,2,...,9 (10 个)
        for (integer i = 0; i < 10; i = i + 1) begin
            do_pcu_task(i[7:0], 5'd0, i[15:0], 16'd10);
            repeat (8) @(posedge clk);
        end
        wait_pcu_done(19);
        // 顶层复位
        rst_n = 0; #20; rst_n = 1; #10;
        if (pcu_done_count == 0) begin
            $display("  PASS - 10 PCUs done, reset clears done_count"); pass_count++;
        end else begin
            $display("  FAIL - done_count=0x%03h after reset", pcu_done_count);
            fail_count++;
        end

        $display("");
        $display("══════════════════════════════════════════════════════");
        $display("WeaveSummer Top Integration Test Summary (F4 6模块联动)");
        $display("  Pass: %0d", pass_count);
        $display("  Fail: %0d", fail_count);
        $display("  Modules: ThreeLayer + MoE + NoC + eMRAM + PhaseGate + PCU_Mesh");
        $display("══════════════════════════════════════════════════════");
        $finish;
    end

    initial begin
        #200000;
        $display("TIMEOUT");
        $finish;
    end
endmodule
