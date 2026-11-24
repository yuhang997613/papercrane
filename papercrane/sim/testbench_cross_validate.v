// ═══════════════════════════════════════════════════════
// 交叉验证测试台 — 输出 cycle-by-cycle 跟踪
// 与 qis_sim_cycle.py 的 Python 模型对比
// ═══════════════════════════════════════════════════════

`timescale 1ns/1ps

module tb_cross_validate;
    reg         clk;
    reg         rst_n;
    reg  [255:0] task_features;
    reg  [15:0]  task_difficulty;
    reg  [15:0]  time_budget_ms;
    reg          task_valid;
    reg  [31:0]  mem_addr, mem_wdata;
    reg          mem_wen, mem_ren;
    reg  [4:0]   noc_local_x, noc_local_y;

    wire [1:0]   selected_layer;
    wire         layer1_active, layer2_active, layer3_active;
    wire [7:0]   confidence;
    wire [3:0]   moe_top_k_0, moe_top_k_1;
    wire [23:0]  flit_out_n, flit_out_e, flit_out_s, flit_out_w, flit_out_local;
    wire         valid_n, valid_e, valid_s, valid_w, valid_local;
    wire [31:0]  mem_rdata;
    wire [3:0]   mem_region_id;
    wire [15:0]  amp_out, phase_out;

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
        .selected_layer(selected_layer),
        .layer1_active(layer1_active),
        .layer2_active(layer2_active),
        .layer3_active(layer3_active),
        .confidence(confidence),
        .task_done(),
        .moe_top_k_0(moe_top_k_0), .moe_top_k_1(moe_top_k_1),
        .mem_region_id(mem_region_id),
        .noc_flit_out_n(flit_out_n)
    );

    initial clk = 0;
    always #5 clk = ~clk;

    // CSV 格式: cycle,sel_layer,l1,l2,l3,conf,topk0,topk1,rdata,region
    integer cycle_count;
    initial begin
        cycle_count = 0;
        // 跟踪文件
        $dumpfile("cross_validate.vcd");
        $dumpvars(0, tb_cross_validate);
    end

    // 周期触发打印
    always @(posedge clk) begin
        if (rst_n) begin
            $display("TRACE,%0d,%0d,%0d,%0d,%0d,%0d,%0d,%0d,%0d,%08x,%0d,%0d,%0d,%0d,%0d,%0d,%0d,%0d,%0d,%0d",
                cycle_count,
                selected_layer, layer1_active, layer2_active, layer3_active, confidence,
                moe_top_k_0, moe_top_k_1,
                mem_rdata, mem_region_id,
                valid_n, valid_e, valid_s, valid_w, valid_local,
                flit_out_n, flit_out_e, flit_out_s, flit_out_w, flit_out_local
            );
            cycle_count = cycle_count + 1;
        end
    end

    initial begin
        // 初始化
        task_features = 0; task_difficulty = 0; time_budget_ms = 0; task_valid = 0;
        mem_addr = 0; mem_wdata = 0; mem_wen = 0; mem_ren = 0;
        noc_local_x = 0; noc_local_y = 0;
        rst_n = 0; #20 rst_n = 1; #10;

        // 任务 1: L1
        task_features = 256'hAAAA5555_AAAA5555_AAAA5555_AAAA5555_AAAA5555_AAAA5555_AAAA5555_AAAA5555;
        task_difficulty = 100; time_budget_ms = 10; task_valid = 1;
        @(posedge clk); #1; task_valid = 0;
        repeat (3) @(posedge clk);

        // 任务 2: L2
        task_features = 256'h12345678_12345678_12345678_12345678_12345678_12345678_12345678_12345678;
        task_difficulty = 100; time_budget_ms = 200; task_valid = 1;
        @(posedge clk); #1; task_valid = 0;
        repeat (3) @(posedge clk);

        // 任务 3: L3
        task_features = 256'hDEADBEEF_DEADBEEF_DEADBEEF_DEADBEEF_DEADBEEF_DEADBEEF_DEADBEEF_DEADBEEF;
        task_difficulty = 200; time_budget_ms = 500; task_valid = 1;
        @(posedge clk); #1; task_valid = 0;
        repeat (3) @(posedge clk);

        // eMRAM 写
        mem_addr = 32'h10000000; mem_wdata = 32'hCAFEBABE; mem_wen = 1;
        @(posedge clk); #1; mem_wen = 0;
        repeat (2) @(posedge clk);

        // eMRAM 读
        mem_addr = 32'h10000000; mem_ren = 1;
        @(posedge clk); #1; mem_ren = 0;
        repeat (2) @(posedge clk);

        $finish;
    end

    initial begin
        #20000;
        $display("TIMEOUT");
        $finish;
    end
endmodule
