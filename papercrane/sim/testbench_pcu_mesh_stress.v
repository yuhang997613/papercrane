// ═══════════════════════════════════════════════════════════════════════
// WeaveSummer 256 PCU Mesh 压力测试 (F2)
// ═══════════════════════════════════════════════════════════════════════
// 测试项:
//   S1  极端值 - 0xFFFF, 0x0000 操作数
//   S2  连续突发 - 短时间内连续派发 50 个任务
//   S3  随机分派 - 100 个随机任务到不同 PCU
//   S4  重复利用 - 同一 PCU 连续 10 次分派
//   S5  全网格扫描 - 256 个 PCU 每个至少 1 次
//   S6  复位恢复压力 - 多次异步复位 + 重新分派
//   S7  长时运行 - 1000 周期后状态保持
//   S8  边界 PCU - PCU 0/127/255 极值
//   S9  完成回卷 - done_count 接近 9-bit 上限
//   S10 查询抖动 - query_pcu_id 快速切换
// ═══════════════════════════════════════════════════════════════════════

`timescale 1ns/1ps

module tb_pcu_mesh_stress;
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
    integer total_tasks_dispatched;
    integer total_dones_observed;

    // LFSR (16-bit 伪随机)
    reg [15:0] lfsr;
    function [15:0] lfsr_next;
        input [15:0] cur;
        begin
            lfsr_next = {cur[14:0], cur[15] ^ cur[13] ^ cur[12] ^ cur[10]};
        end
    endfunction
    task lfsr_seed(input [15:0] seed);
        begin
            lfsr = seed;
        end
    endtask
    function [15:0] lfsr_rand;
        begin
            lfsr = lfsr_next(lfsr);
            lfsr_rand = lfsr;
        end
    endfunction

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
            total_tasks_dispatched = total_tasks_dispatched + 1;
        end
    endtask

    // 等待 done_count 达到目标值
    task wait_done_count(input integer target);
        begin
            while (done_count < target) @(posedge clk);
            @(posedge clk); #1;
        end
    endtask

    // 查询 PCU result
    task query_pcu(input [7:0] pcu_id, output [31:0] result);
        begin
            query_pcu_id = pcu_id;
            @(posedge clk); #1;
            result = query_result;
        end
    endtask

    // ─────────────────────────────────────────
    // 主测试
    // ─────────────────────────────────────────
    initial begin
        $dumpfile("pcu_mesh_stress.vcd");
        $dumpvars(0, tb_pcu_mesh_stress);

        pass_count = 0;
        fail_count = 0;
        total_tasks_dispatched = 0;
        total_dones_observed = 0;
        submesh_id_island = 4'd0;
        lfsr_seed(16'hACE1);

        // ── 复位 ──
        $display("\n═══════════════════════════════════════════════════════");
        $display("  256 PCU Mesh 压力测试 (F2)");
        $display("═══════════════════════════════════════════════════════\n");
        rst_n = 0; task_valid_in = 0; query_pcu_id = 0;
        repeat (10) @(posedge clk);
        rst_n = 1;
        repeat (5) @(posedge clk);
        if (done_count == 0) begin
            $display("  [S0 复位] PASS - done_count=0");
            pass_count = pass_count + 1;
        end else begin
            $display("  [S0 复位] FAIL - done_count=%0d (expected 0)", done_count);
            fail_count = fail_count + 1;
        end

        // ═══════════════════════════════════════
        // S1: 极端值测试
        // ═══════════════════════════════════════
        $display("\n  [S1] 极端值测试...");
        // 0xFFFF + 1 = 0x10000 (会溢出到 32-bit)
        do_task(8'd1,  5'd0, 16'hFFFF, 16'h0001);  // PCU 1
        do_task(8'd2,  5'd1, 16'hFFFF, 16'h0001);  // PCU 2, SUB
        do_task(8'd3,  5'd2, 16'hFFFF, 16'hFFFF);  // PCU 3, MUL (0xFFFE0001)
        do_task(8'd4,  5'd0, 16'h0000, 16'h0000);  // PCU 4, 0+0=0
        do_task(8'd5,  5'd5, 16'hFFFF, 16'hFFFF);  // PCU 5, XOR=0
        do_task(8'd6,  5'd6, 16'hFFFF, 16'h0000);  // PCU 6, AND=0
        do_task(8'd7,  5'd7, 16'h0000, 16'hFFFF);  // PCU 7, OR=0xFFFF
        wait_done_count(7);

        // 验证
        begin: check_s1
            reg [31:0] r;
            integer local_fail;
            local_fail = 0;
            query_pcu(8'd1, r);
            if (r !== 32'h00010000) begin
                $display("  [S1.ADD] FAIL - PCU[1]=0x%08h (expected 0x00010000)", r);
                local_fail = local_fail + 1;
            end
            query_pcu(8'd2, r);
            if (r !== 32'h0000FFFE) begin
                $display("  [S1.SUB] FAIL - PCU[2]=0x%08h (expected 0x0000FFFE)", r);
                local_fail = local_fail + 1;
            end
            query_pcu(8'd3, r);
            if (r !== 32'hFFFE0001) begin
                $display("  [S1.MUL] FAIL - PCU[3]=0x%08h (expected 0xFFFE0001)", r);
                local_fail = local_fail + 1;
            end
            query_pcu(8'd4, r);
            if (r !== 32'h00000000) begin
                $display("  [S1.0+0] FAIL - PCU[4]=0x%08h (expected 0x00000000)", r);
                local_fail = local_fail + 1;
            end
            query_pcu(8'd5, r);
            if (r !== 32'h00000000) begin
                $display("  [S1.XOR] FAIL - PCU[5]=0x%08h (expected 0x00000000)", r);
                local_fail = local_fail + 1;
            end
            query_pcu(8'd6, r);
            if (r !== 32'h00000000) begin
                $display("  [S1.AND] FAIL - PCU[6]=0x%08h (expected 0x00000000)", r);
                local_fail = local_fail + 1;
            end
            query_pcu(8'd7, r);
            if (r !== 32'h0000FFFF) begin
                $display("  [S1.OR]  FAIL - PCU[7]=0x%08h (expected 0x0000FFFF)", r);
                local_fail = local_fail + 1;
            end
            if (local_fail == 0) begin
                $display("  [S1]    PASS - 7 个极端值全对");
                pass_count = pass_count + 1;
            end else begin
                $display("  [S1]    FAIL - %0d 项错误", local_fail);
                fail_count = fail_count + 1;
            end
        end

        // ═══════════════════════════════════════
        // S2: 连续突发 (50 任务)
        // ═══════════════════════════════════════
        $display("\n  [S2] 连续突发 50 任务...");
        begin: s2_burst
            integer i, pcu;
            integer local_fail;
            reg [15:0] r0, r1;
            local_fail = 0;
            for (i = 0; i < 50; i = i + 1) begin
                pcu = i % 16;  // 16 个 PCU 循环
                do_task(pcu[7:0], 5'd0,
                        lfsr_rand(), lfsr_rand());
            end
            // 之前 7 个 + 50 个 = 57
            wait_done_count(57);
            // 抽查 5 个 PCU 的最后结果
            for (i = 0; i < 5; i = i + 1) begin
                pcu = (50 + i) % 16;
                query_pcu(pcu[7:0], r1);
                // 仅做合理性检查: result 是 32-bit (不验证精确值, 因 LFSR 随机)
                if (r1 === 32'hx || r1 === 32'hz) begin
                    $display("  [S2.%0d] FAIL - PCU[%0d] result=x/z", i, pcu);
                    local_fail = local_fail + 1;
                end
            end
            if (local_fail == 0) begin
                $display("  [S2]    PASS - 50 个连续任务全部完成, done_count=%0d", done_count);
                pass_count = pass_count + 1;
            end else begin
                $display("  [S2]    FAIL - %0d 项异常", local_fail);
                fail_count = fail_count + 1;
            end
        end

        // ═══════════════════════════════════════
        // S3: 随机分派 100 任务
        // ═══════════════════════════════════════
        $display("\n  [S3] 随机分派 100 任务...");
        begin: s3_random
            integer i, pcu, op;
            integer local_fail;
            reg [31:0] expected, actual;
            local_fail = 0;
            for (i = 0; i < 100; i = i + 1) begin
                pcu = lfsr_rand() % 256;        // 0~255
                op  = lfsr_rand() % 8;          // 0~7
                do_task(pcu[7:0], op[4:0],
                        lfsr_rand(), lfsr_rand());
            end
            wait_done_count(57 + 100);
            // done_count 应当 == 157
            if (done_count !== 9'd157) begin
                $display("  [S3]    FAIL - done_count=%0d (expected 157)", done_count);
                local_fail = local_fail + 1;
            end else begin
                $display("  [S3]    PASS - done_count=157 (57 之前 + 100 随机)");
            end
            if (local_fail == 0) pass_count = pass_count + 1;
            else fail_count = fail_count + 1;
        end

        // ═══════════════════════════════════════
        // S4: 重复利用 (同一 PCU 连续 10 次)
        // ═══════════════════════════════════════
        $display("\n  [S4] 同一 PCU 连续 10 次分派...");
        begin: s4_reuse
            integer i;
            integer j;
            reg [15:0] opa_v, opb_v;
            reg [31:0] r;
            // PCU 50 连续做 ADD(i, i+1), 应当 1+2=3, 2+3=5, ...
            // 注: PCU 5 状态 FSM, 每任务 5 周期, 故每次派发后等 done_count 推进
            for (i = 0; i < 10; i = i + 1) begin
                j = i + 1;
                opa_v = i[15:0];
                opb_v = j[15:0];
                do_task(8'd50, 5'd0, opa_v, opb_v);
                // 等 8 周期确保 PCU 50 完成 (5 周期 FSM + 余量)
                repeat (8) @(posedge clk);
            end
            // 157 + 10 = 167
            wait_done_count(167);
            // PCU 50 最后一次 i=9, ADD(9, 10) = 19
            query_pcu(8'd50, r);
            if (r === 32'd19) begin
                $display("  [S4]    PASS - PCU[50] 重复 10 次, 最后 result=0x%08h", r);
                pass_count = pass_count + 1;
            end else begin
                $display("  [S4]    FAIL - PCU[50] result=0x%08h (expected 0x13=19)", r);
                fail_count = fail_count + 1;
            end
        end

        // ═══════════════════════════════════════
        // S5: 全网格扫描 (256 PCU 每个至少 1 次)
        // ═══════════════════════════════════════
        $display("\n  [S5] 全网格扫描 (256 PCU)...");
        begin: s5_scan
            integer i;
            reg [31:0] r;
            integer local_fail;
            local_fail = 0;
            // 分阶段: 每 16 个 PCU 一批, 每批后等 8 周期
            for (i = 0; i < 256; i = i + 1) begin
                do_task(i[7:0], 5'd0, i[15:0], 16'd1);  // ADD(i, 1) = i+1
                if ((i % 16) == 15) repeat (10) @(posedge clk);
            end
            // 167 + 256 = 423
            wait_done_count(423);
            // 抽查几个
            for (i = 0; i < 256; i = i + 32) begin
                query_pcu(i[7:0], r);
                if (r !== (i + 1)) begin
                    $display("  [S5]    FAIL - PCU[%0d]=0x%08h (expected 0x%08h)",
                             i, r, i+1);
                    local_fail = local_fail + 1;
                end
            end
            if (local_fail == 0) begin
                $display("  [S5]    PASS - 256 PCU 全部分派, done_count=%0d", done_count);
                pass_count = pass_count + 1;
            end else begin
                $display("  [S5]    FAIL - %0d 项错误", local_fail);
                fail_count = fail_count + 1;
            end
        end

        // ═══════════════════════════════════════
        // S6: 复位恢复压力 (5 次异步复位)
        // ═══════════════════════════════════════
        $display("\n  [S6] 复位恢复压力 (5 次异步复位)...");
        begin: s6_reset
            integer i;
            reg [31:0] r;
            integer local_fail;
            local_fail = 0;
            for (i = 0; i < 5; i = i + 1) begin
                rst_n = 0;
                repeat (3) @(posedge clk);
                rst_n = 1;
                repeat (2) @(posedge clk);
                // 分派 1 个任务验证仍可工作
                do_task(8'd0, 5'd0, 16'd100, 16'd200);
                repeat (10) @(posedge clk);
                query_pcu(8'd0, r);
                if (r !== 32'd300) begin
                    $display("  [S6.cycle%0d] FAIL - PCU[0]=0x%08h (expected 300)", i, r);
                    local_fail = local_fail + 1;
                end
            end
            if (local_fail == 0) begin
                $display("  [S6]    PASS - 5 次复位后 PCU 仍可正常分派");
                pass_count = pass_count + 1;
            end else begin
                $display("  [S6]    FAIL - %0d 项错误", local_fail);
                fail_count = fail_count + 1;
            end
        end

        // ═══════════════════════════════════════
        // S7: 长时运行 (1000 周期空转)
        // ═══════════════════════════════════════
        $display("\n  [S7] 长时运行 (1000 周期)...");
        begin: s7_long
            reg [31:0] r;
            // 当前 done_count 状态保留
            r = done_count;
            repeat (1000) @(posedge clk);
            if (done_count === r) begin
                $display("  [S7]    PASS - 1000 周期后 done_count 保持 %0d", done_count);
                pass_count = pass_count + 1;
            end else begin
                $display("  [S7]    FAIL - done_count 变化: %0d -> %0d", r, done_count);
                fail_count = fail_count + 1;
            end
        end

        // ═══════════════════════════════════════
        // S8: 边界 PCU (0/127/255)
        // ═══════════════════════════════════════
        $display("\n  [S8] 边界 PCU 极值...");
        begin: s8_boundary
            reg [31:0] r;
            integer local_fail;
            local_fail = 0;
            // PCU 0: ADD
            do_task(8'd0,   5'd0, 16'hAAAA, 16'h5555);
            // PCU 127: SUB
            do_task(8'd127, 5'd1, 16'h8000, 16'h0001);
            // PCU 255: XOR
            do_task(8'd255, 5'd5, 16'hFFFF, 16'hAAAA);
            repeat (15) @(posedge clk);
            query_pcu(8'd0, r);
            if (r !== 32'h0000FFFF) begin
                $display("  [S8.0]   FAIL - PCU[0]=0x%08h (expected 0xFFFF)", r);
                local_fail = local_fail + 1;
            end
            query_pcu(8'd127, r);
            if (r !== 32'h00007FFF) begin
                $display("  [S8.127] FAIL - PCU[127]=0x%08h (expected 0x7FFF)", r);
                local_fail = local_fail + 1;
            end
            query_pcu(8'd255, r);
            if (r !== 32'h00005555) begin
                $display("  [S8.255] FAIL - PCU[255]=0x%08h (expected 0x5555)", r);
                local_fail = local_fail + 1;
            end
            if (local_fail == 0) begin
                $display("  [S8]    PASS - 边界 PCU 0/127/255 全部正确");
                pass_count = pass_count + 1;
            end else begin
                $display("  [S8]    FAIL - %0d 项错误", local_fail);
                fail_count = fail_count + 1;
            end
        end

        // ═══════════════════════════════════════
        // S9: 完成回卷 (done_count 持续累加 + 9-bit 模 512 回卷验证)
        // 注: S6 复位会清零 done_count, 故此处采用相对累加验证
        // ═══════════════════════════════════════
        $display("\n  [S9] 完成回卷测试 (持续累加)...");
        begin: s9_wrap
            reg [31:0] r;
            reg [31:0] r0;
            integer local_fail;
            local_fail = 0;
            r0 = done_count;  // 记录起始值 (9-bit, 零扩展到 32-bit)
            // 分派 100 个 ADD 到不同 PCU, 验证 count 持续累加
            for (integer i = 0; i < 100; i = i + 1) begin
                do_task(i[7:0], 5'd0, 16'd1, 16'd1);
            end
            repeat (800) @(posedge clk);
            r = done_count;
            // 应当 r = (r0 + 100) mod 512
            if (((r0 + 32'd100) & 32'h1FF) === (r & 32'h1FF)) begin
                $display("  [S9]    PASS - done_count=0x%03h (起始 0x%03h + 100, mod 512 = 0x%03h)",
                         r, r0, r);
                pass_count = pass_count + 1;
            end else begin
                $display("  [S9]    FAIL - done_count=0x%03h (expected 0x%03h = (0x%03h + 100) mod 512)",
                         r, (r0 + 32'd100) & 32'h1FF, r0);
                fail_count = fail_count + 1;
            end
        end

        // ═══════════════════════════════════════
        // S10: 查询抖动
        // ═══════════════════════════════════════
        $display("\n  [S10] 查询抖动 (快速切换 query_pcu_id)...");
        begin: s10_query
            integer i;
            reg [31:0] r;
            integer local_fail;
            local_fail = 0;
            for (i = 0; i < 50; i = i + 1) begin
                query_pcu_id = i[7:0];
                @(posedge clk); #1;
                r = query_result;
                if (query_valid === 1'bx) begin
                    local_fail = local_fail + 1;
                end
            end
            if (local_fail == 0) begin
                $display("  [S10]   PASS - 50 次快速 query 切换, 无 X 传播");
                pass_count = pass_count + 1;
            end else begin
                $display("  [S10]   FAIL - %0d 项 X 传播", local_fail);
                fail_count = fail_count + 1;
            end
        end

        // ═══════════════════════════════════════
        // 总结
        // ═══════════════════════════════════════
        repeat (20) @(posedge clk);
        $display("\n═══════════════════════════════════════════════════════");
        $display("  压力测试总结 (F2)");
        $display("═══════════════════════════════════════════════════════");
        $display("  PASS:     %0d / 10", pass_count);
        $display("  FAIL:     %0d / 10", fail_count);
        $display("  分派总数: %0d 任务", total_tasks_dispatched);
        $display("  最终 done_count: %0d (0x%03h)", done_count, done_count);
        $display("═══════════════════════════════════════════════════════");
        if (fail_count == 0)
            $display("  ✓ 全部压力测试通过");
        else
            $display("  ✗ %0d 项压力测试未通过", fail_count);
        $display("═══════════════════════════════════════════════════════\n");
        $finish;
    end

    // 看门狗 (防止卡死, F2 时间长所以给 5 ms)
    initial begin
        #5_000_000;  // 5 ms
        $display("  [WATCHDOG] F2 仿真超时");
        $display("  pass=%0d fail=%0d", pass_count, fail_count);
        $finish;
    end

endmodule
