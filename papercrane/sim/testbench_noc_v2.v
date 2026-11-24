// ═══════════════════════════════════════════════════════
// NoC v2 Router Testbench
// 验证: 24-bit 量子 flit 路由 (N/E/S/W 四方向)
// ═══════════════════════════════════════════════════════

`timescale 1ns/1ps

module tb_noc_v2_router;
    reg         clk;
    reg         rst_n;
    reg  [23:0] flit_in;
    reg         valid_in;
    wire        ready_out;
    wire [23:0] flit_out_n, flit_out_e, flit_out_s, flit_out_w;
    wire        valid_n, valid_e, valid_s, valid_w;
    reg  [4:0]  local_x, local_y;

    noc_v2_router dut (
        .clk(clk), .rst_n(rst_n),
        .flit_in(flit_in), .valid_in(valid_in), .ready_out(ready_out),
        .flit_out_n(flit_out_n), .flit_out_e(flit_out_e),
        .flit_out_s(flit_out_s), .flit_out_w(flit_out_w),
        .valid_n(valid_n), .valid_e(valid_e),
        .valid_s(valid_s), .valid_w(valid_w),
        .local_x(local_x), .local_y(local_y)
    );

    initial clk = 0;
    always #5 clk = ~clk;

    integer pass_count, fail_count;
    initial begin
        $dumpfile("noc_v2.vcd");
        $dumpvars(0, tb_noc_v2_router);

        pass_count = 0; fail_count = 0;
        rst_n = 0; valid_in = 0; flit_in = 0;
        local_x = 5'd8; local_y = 5'd8;  // 当前节点 (8,8)
        #20 rst_n = 1; #10;

        // Test 1: 发送到 (10, 8) - 往东
        $display("[Test 1] Send to (10, 8) - should route East");
        flit_in = {2'b00, 2'b01, 5'd10, 5'd8, 1'b0, 9'h123};
        valid_in = 1;
        @(posedge clk); #1;
        $display("  valid_n=%b, valid_e=%b, valid_s=%b, valid_w=%b",
                 valid_n, valid_e, valid_s, valid_w);
        if (valid_e && !valid_n && !valid_s && !valid_w) begin
            $display("  PASS - East routing correct");
            pass_count = pass_count + 1;
        end else begin
            $display("  FAIL");
            fail_count = fail_count + 1;
        end
        valid_in = 0;
        #5;

        // Test 2: 发送到 (5, 8) - 往西
        $display("[Test 2] Send to (5, 8) - should route West");
        flit_in = {2'b00, 2'b01, 5'd5, 5'd8, 1'b0, 9'h456};
        valid_in = 1;
        @(posedge clk); #1;
        if (valid_w && !valid_n && !valid_e && !valid_s) begin
            $display("  PASS");
            pass_count = pass_count + 1;
        end else begin
            $display("  FAIL");
            fail_count = fail_count + 1;
        end
        valid_in = 0;
        #5;

        // Test 3: 发送到 (8, 10) - 往北
        $display("[Test 3] Send to (8, 10) - should route North");
        flit_in = {2'b00, 2'b01, 5'd8, 5'd10, 1'b0, 9'h789};
        valid_in = 1;
        @(posedge clk); #1;
        if (valid_n && !valid_w && !valid_e && !valid_s) begin
            $display("  PASS");
            pass_count = pass_count + 1;
        end else begin
            $display("  FAIL");
            fail_count = fail_count + 1;
        end
        valid_in = 0;
        #5;

        // Test 4: 发送到 (8, 5) - 往南
        $display("[Test 4] Send to (8, 5) - should route South");
        flit_in = {2'b00, 2'b01, 5'd8, 5'd5, 1'b0, 9'hABC};
        valid_in = 1;
        @(posedge clk); #1;
        if (valid_s && !valid_n && !valid_e && !valid_w) begin
            $display("  PASS");
            pass_count = pass_count + 1;
        end else begin
            $display("  FAIL");
            fail_count = fail_count + 1;
        end
        valid_in = 0;

        $display("");
        $display("══════════════════════════════════════");
        $display("NoC v2 Test Summary: %0d/%0d passed", pass_count, pass_count + fail_count);
        $display("══════════════════════════════════════");
        $finish;
    end

    initial begin #5000; $display("TIMEOUT"); $finish; end
endmodule
