// ═══════════════════════════════════════════════════════
// eMRAM v2 Controller Testbench
// 验证: 8 区域寻址、读写、跨区域不干扰
// ═══════════════════════════════════════════════════════

`timescale 1ns/1ps

module tb_emram_v2_ctrl;
    reg         clk;
    reg         rst_n;
    reg  [31:0] addr;
    reg  [31:0] wdata;
    reg         wen;
    reg         ren;
    wire [31:0] rdata;
    wire        ready;
    wire [3:0]  region_id;

    // DUT
    emram_v2_ctrl dut (
        .clk(clk), .rst_n(rst_n),
        .addr(addr), .wdata(wdata), .rdata(rdata),
        .wen(wen), .ren(ren), .ready(ready), .region_id(region_id)
    );

    // Clock
    initial clk = 0;
    always #5 clk = ~clk;  // 100 MHz

    // Test
    integer pass_count, fail_count;
    reg [31:0] expected;

    initial begin
        // VCD 波形生成 (供 GTKWave 可视化)
        $dumpfile("emram_v2.vcd");
        $dumpvars(0, tb_emram_v2_ctrl);

        pass_count = 0;
        fail_count = 0;
        rst_n = 0;
        wen = 0; ren = 0;
        addr = 0; wdata = 0;

        #20 rst_n = 1;
        #10;

        // Test 1: 写入 QSQL_DATA (32-bit addr: 0x10000000)
        $display("[Test 1] Write QSQL_DATA at 0x10000000");
        addr = 32'h10000000; wdata = 32'hDEADBEEF; wen = 1; ren = 0;
        @(posedge clk); #1;
        wen = 0;
        $display("  region_id=%h, wdata=%h", region_id, wdata);

        // Test 2: 读回
        $display("[Test 2] Read back from 0x10000000");
        addr = 32'h10000000; ren = 1; wen = 0;
        @(posedge clk); #1;
        $display("  rdata=%h (expected 0xDEADBEEF)", rdata);
        if (rdata == 32'hDEADBEEF) begin
            $display("  PASS");
            pass_count = pass_count + 1;
        end else begin
            $display("  FAIL");
            fail_count = fail_count + 1;
        end
        ren = 0;

        // Test 3: 写入 QTX_BUFFER (0x12000000)
        $display("[Test 3] Write QTX_BUFFER at 0x12000000");
        addr = 32'h12000000; wdata = 32'hCAFEBABE; wen = 1; ren = 0;
        @(posedge clk); #1;
        wen = 0;

        // Test 4: 验证 QSQL_DATA 内容未被破坏
        $display("[Test 4] Read QSQL_DATA again (should be DEADBEEF)");
        addr = 32'h10000000; ren = 1;
        @(posedge clk); #1;
        $display("  rdata=%h", rdata);
        if (rdata == 32'hDEADBEEF) begin
            $display("  PASS - isolation between regions");
            pass_count = pass_count + 1;
        end else begin
            $display("  FAIL - cross-region corruption");
            fail_count = fail_count + 1;
        end
        ren = 0;

        // Test 5: 写入 QVC_BRANCH (0x14000000)
        $display("[Test 5] Write QVC_BRANCH at 0x14000000");
        addr = 32'h14000000; wdata = 32'h5A5A5A5A; wen = 1;
        @(posedge clk); #1;
        wen = 0;
        #5;
        ren = 1;
        @(posedge clk); #1;
        $display("  rdata=%h (expected 0x5A5A5A5A)", rdata);
        if (rdata == 32'h5A5A5A5A) pass_count = pass_count + 1;
        else fail_count = fail_count + 1;
        ren = 0;

        // 总结
        $display("");
        $display("══════════════════════════════════════");
        $display("eMRAM v2 Test Summary");
        $display("  Pass: %0d", pass_count);
        $display("  Fail: %0d", fail_count);
        $display("══════════════════════════════════════");
        $finish;
    end

    // Timeout
    initial begin
        #10000;
        $display("TIMEOUT");
        $finish;
    end
endmodule
