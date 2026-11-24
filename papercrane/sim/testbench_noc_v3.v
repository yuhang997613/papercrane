// ═══════════════════════════════════════════════════════
// NoC v3 Router 测试 (5 端口 + XY 路由 + 信用反压)
// ═══════════════════════════════════════════════════════

`timescale 1ns/1ps

module tb_noc_v3;
    reg         clk;
    reg         rst_n;
    reg  [23:0] flit_in;
    reg         valid_in;
    wire        ready_out;

    // 4 方向网格
    reg  [23:0] flit_rx_n, flit_rx_e, flit_rx_s, flit_rx_w;
    reg         valid_rx_n, valid_rx_e, valid_rx_s, valid_rx_w;
    wire        ready_tx_n, ready_tx_e, ready_tx_s, ready_tx_w;

    // 5 方向输出
    wire [23:0] flit_out_n, flit_out_e, flit_out_s, flit_out_w, flit_out_local;
    wire        valid_n, valid_e, valid_s, valid_w, valid_local;

    reg  [4:0]  local_x, local_y;

    noc_v3_router dut (
        .clk(clk), .rst_n(rst_n),
        .flit_in(flit_in), .valid_in(valid_in), .ready_out(ready_out),
        .flit_rx_n(flit_rx_n), .flit_rx_e(flit_rx_e),
        .flit_rx_s(flit_rx_s), .flit_rx_w(flit_rx_w),
        .valid_rx_n(valid_rx_n), .valid_rx_e(valid_rx_e),
        .valid_rx_s(valid_rx_s), .valid_rx_w(valid_rx_w),
        .ready_tx_n(ready_tx_n), .ready_tx_e(ready_tx_e),
        .ready_tx_s(ready_tx_s), .ready_tx_w(ready_tx_w),
        .flit_out_n(flit_out_n), .flit_out_e(flit_out_e),
        .flit_out_s(flit_out_s), .flit_out_w(flit_out_w),
        .flit_out_local(flit_out_local),
        .valid_n(valid_n), .valid_e(valid_e),
        .valid_s(valid_s), .valid_w(valid_w), .valid_local(valid_local),
        .local_x(local_x), .local_y(local_y)
    );

    initial clk = 0;
    always #5 clk = ~clk;

    integer pass_count, fail_count;

    // 检查单个方向是否触发
    task check_one(input [255:0] dir_name, input actual, input expected, input [255:0] test_msg);
        begin
            if (actual === expected) begin
                $display("  PASS - %0s", test_msg);
                pass_count = pass_count + 1;
            end else begin
                $display("  FAIL - %0s expected=%b actual=%b", test_msg, expected, actual);
                fail_count = fail_count + 1;
            end
        end
    endtask

    initial begin
        $dumpfile("noc_v3.vcd");
        $dumpvars(0, tb_noc_v3);

        pass_count = 0; fail_count = 0;
        rst_n = 0; valid_in = 0; flit_in = 0;
        local_x = 5'd4; local_y = 5'd4;  // 节点 (4,4)
        // 接收端默认无效
        flit_rx_n = 0; flit_rx_e = 0; flit_rx_s = 0; flit_rx_w = 0;
        valid_rx_n = 0; valid_rx_e = 0; valid_rx_s = 0; valid_rx_w = 0;
        #20 rst_n = 1; #10;

        // ─── Test 1: 本地命中 → Local 端口 ───
        $display("[Test 1] Local hit (4,4) -> (4,4) -> expect valid_local");
        flit_in  = {2'd0, 2'd0, 5'd4, 5'd4, 1'b0, 9'h100};
        valid_in = 1;
        #1;
        check_one(0, valid_local, 1'b1, "routed to local");
        @(posedge clk); #1; valid_in = 0; #5;

        // ─── Test 2: dst.x > local.x → East (X 优先) ───
        $display("[Test 2] dst (8,4) from (4,4) -> expect valid_e (X 优先)");
        flit_in  = {2'd0, 2'd0, 5'd8, 5'd4, 1'b0, 9'h101};
        valid_in = 1;
        #1;
        check_one(0, valid_e,     1'b1, "valid_e set");
        check_one(0, valid_n,     1'b0, "valid_n cleared");
        check_one(0, valid_s,     1'b0, "valid_s cleared");
        check_one(0, valid_w,     1'b0, "valid_w cleared");
        check_one(0, valid_local, 1'b0, "valid_local cleared");
        @(posedge clk); #1; valid_in = 0; #5;

        // ─── Test 3: dst.x < local.x → West ───
        $display("[Test 3] dst (1,4) from (4,4) -> expect valid_w");
        flit_in  = {2'd0, 2'd0, 5'd1, 5'd4, 1'b0, 9'h102};
        valid_in = 1;
        #1;
        check_one(0, valid_w, 1'b1, "valid_w set");
        check_one(0, valid_e, 1'b0, "valid_e cleared (X 反向不冲突)");
        @(posedge clk); #1; valid_in = 0; #5;

        // ─── Test 4: X 相等, dst.y > local.y → North ───
        $display("[Test 4] dst (4,10) from (4,4) -> expect valid_n");
        flit_in  = {2'd0, 2'd0, 5'd4, 5'd10, 1'b0, 9'h103};
        valid_in = 1;
        #1;
        check_one(0, valid_n, 1'b1, "valid_n set");
        check_one(0, valid_e, 1'b0, "valid_e cleared (X 已对齐)");
        check_one(0, valid_w, 1'b0, "valid_w cleared (X 已对齐)");
        @(posedge clk); #1; valid_in = 0; #5;

        // ─── Test 5: X 相等, dst.y < local.y → South ───
        $display("[Test 5] dst (4,0) from (4,4) -> expect valid_s");
        flit_in  = {2'd0, 2'd0, 5'd4, 5'd0, 1'b0, 9'h104};
        valid_in = 1;
        #1;
        check_one(0, valid_s, 1'b1, "valid_s set");
        @(posedge clk); #1; valid_in = 0; #5;

        // ─── Test 6: 验证 XY 无冲突 (8,10) 应当走 East (X 优先) ───
        $display("[Test 6] dst (8,10) from (4,4) -> expect single East (XY 无冲突)");
        flit_in  = {2'd0, 2'd0, 5'd8, 5'd10, 1'b0, 9'h105};
        valid_in = 1;
        #1;
        if (valid_e == 1 && valid_n == 0 && valid_s == 0 && valid_w == 0 && valid_local == 0) begin
            $display("  PASS - single direction (east only)"); pass_count++;
        end else begin
            $display("  FAIL - conflict: e=%b n=%b s=%b w=%b l=%b",
                     valid_e, valid_n, valid_s, valid_w, valid_local);
            fail_count++;
        end
        @(posedge clk); #1; valid_in = 0; #5;

        // ─── Test 7: 协议/信道 ID 保持 (QVC) ───
        $display("[Test 7] QChan=3 QType=2 (QVC) preserved through routing");
        flit_in  = {2'd3, 2'd2, 5'd8, 5'd4, 1'b0, 9'h123};  // → East
        valid_in = 1;
        @(posedge clk); #1;  // 等待 flit 寄存到 flit_out_e
        if (flit_out_e[23:20] == 4'b1110) begin
            $display("  PASS - flit_out_e[23:20] = 1110 (QChan=3 QType=2)"); pass_count++;
        end else begin
            $display("  FAIL - flit_out_e[23:20]=%b", flit_out_e[23:20]); fail_count++;
        end
        valid_in = 0; #5;

        // ─── Test 8: 复位恢复 ───
        $display("[Test 8] Reset clears all flit_out");
        flit_in  = {2'd0, 2'd0, 5'd8, 5'd8, 1'b0, 9'h1FF};
        valid_in = 1;
        @(posedge clk); #1;
        valid_in = 0;  // 先拉低, 再复位
        #5;
        rst_n = 0; #20; rst_n = 1; #10;
        $display("  flit_out_n=%h e=%h s=%h w=%h local=%h",
                 flit_out_n, flit_out_e, flit_out_s, flit_out_w, flit_out_local);
        if (flit_out_n == 0 && flit_out_e == 0 && flit_out_s == 0 && flit_out_w == 0 && flit_out_local == 0) begin
            $display("  PASS - all flit_out cleared"); pass_count++;
        end else begin
            $display("  FAIL - some flit_out nonzero"); fail_count++;
        end

        $display("");
        $display("══════════════════════════════════════════════════════");
        $display("NoC v3 (XY 5-Port) Test Summary");
        $display("  Pass: %0d", pass_count);
        $display("  Fail: %0d", fail_count);
        $display("══════════════════════════════════════════════════════");
        $finish;
    end

    initial begin
        #20000;
        $display("TIMEOUT");
        $finish;
    end
endmodule
