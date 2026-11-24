// ═══════════════════════════════════════════════════════
// Phase Gate Unit Testbench
// 验证: 量子相位旋转 |ψ'⟩ = e^(iφ)|ψ⟩
// ═══════════════════════════════════════════════════════

`timescale 1ns/1ps

module tb_phase_gate_unit;
    reg         clk;
    reg         rst_n;
    reg  [15:0] amp_in;
    reg  [15:0] phase_in;
    reg  [15:0] phase_delta;
    reg         en;
    wire [15:0] amp_out;
    wire [15:0] phase_out;

    phase_gate_unit dut (
        .clk(clk), .rst_n(rst_n),
        .amp_in(amp_in), .phase_in(phase_in), .phase_delta(phase_delta),
        .en(en), .amp_out(amp_out), .phase_out(phase_out)
    );

    initial clk = 0;
    always #5 clk = ~clk;

    integer pass_count, fail_count;
    initial begin
        $dumpfile("phase_gate.vcd");
        $dumpvars(0, tb_phase_gate_unit);

        pass_count = 0; fail_count = 0;
        rst_n = 0; en = 0;
        amp_in = 0; phase_in = 0; phase_delta = 0;
        #20 rst_n = 1; #10;

        // Test 1: 简单相位累加
        $display("[Test 1] Phase accumulation 100 + 50 = 150");
        amp_in = 16'd100; phase_in = 16'd100; phase_delta = 16'd50;
        en = 1;
        @(posedge clk); #1;
        en = 0;
        $display("  amp_out=%d (expected 100), phase_out=%d (expected 150)",
                 amp_out, phase_out);
        if (amp_out == 16'd100 && phase_out == 16'd150) begin
            $display("  PASS");
            pass_count = pass_count + 1;
        end else begin
            $display("  FAIL");
            fail_count = fail_count + 1;
        end

        // Test 2: 振幅保持, 相位再次累加
        $display("[Test 2] Phase accumulate: 150 + 25 = 175");
        phase_in = phase_out; phase_delta = 16'd25;
        en = 1;
        @(posedge clk); #1;
        en = 0;
        if (amp_out == 16'd100 && phase_out == 16'd175) begin
            $display("  PASS");
            pass_count = pass_count + 1;
        end else begin
            $display("  FAIL");
            fail_count = fail_count + 1;
        end

        // Test 3: 边界 - 大振幅
        $display("[Test 3] Maximum amplitude 65535");
        amp_in = 16'hFFFF; phase_in = 16'd0; phase_delta = 16'd0;
        en = 1;
        @(posedge clk); #1;
        en = 0;
        if (amp_out == 16'hFFFF && phase_out == 16'd0) begin
            $display("  PASS");
            pass_count = pass_count + 1;
        end else begin
            $display("  FAIL");
            fail_count = fail_count + 1;
        end

        $display("");
        $display("══════════════════════════════════════");
        $display("Phase Gate Test Summary: %0d/%0d", pass_count, pass_count+fail_count);
        $display("══════════════════════════════════════");
        $finish;
    end

    initial begin #5000; $display("TIMEOUT"); $finish; end
endmodule
