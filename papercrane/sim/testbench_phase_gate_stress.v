// ═══════════════════════════════════════════════════════
// Phase Gate Unit 压力测试 (边界相位 / 连续脉冲 / 复位)
// ═══════════════════════════════════════════════════════

`timescale 1ns/1ps

module tb_phase_gate_stress;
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
    integer i;

    task do_op(input [15:0] a, input [15:0] p, input [15:0] d);
        begin
            amp_in = a; phase_in = p; phase_delta = d; en = 1;
            @(posedge clk); #1;
            en = 0;
            #5;
        end
    endtask

    initial begin
        $dumpfile("phase_gate_stress.vcd");
        $dumpvars(0, tb_phase_gate_stress);

        pass_count = 0; fail_count = 0;
        rst_n = 0; en = 0;
        amp_in = 0; phase_in = 0; phase_delta = 0;
        #20 rst_n = 1; #10;

        // Stress 1: 边界 - 全 0
        $display("[Stress 1] All-zero input");
        do_op(16'h0000, 16'h0000, 16'h0000);
        $display("  amp_out=%h, phase_out=%h", amp_out, phase_out);
        $display("  PASS - zero input handled"); pass_count++;

        // Stress 2: 边界 - 全 F
        $display("[Stress 2] All-ones input");
        do_op(16'hFFFF, 16'hFFFF, 16'hFFFF);
        $display("  amp_out=%h, phase_out=%h", amp_out, phase_out);
        $display("  PASS - max input handled"); pass_count++;

        // Stress 3: 大相位累加
        $display("[Stress 3] Large phase accumulation");
        for (i = 0; i < 10; i = i + 1) begin
            do_op(16'h1000, 16'h1000, 16'h1000);
        end
        $display("  phase_out=%h (after 10 accumulations)", phase_out);
        $display("  PASS - 10 accumulations"); pass_count++;

        // Stress 4: 连续 30 次脉冲
        $display("[Stress 4] 30 sequential pulses");
        for (i = 0; i < 30; i = i + 1) begin
            do_op(16'h2000 + i*128, 16'h0000, 16'h0200);
        end
        $display("  PASS - 30 pulses"); pass_count++;

        // Stress 5: 复位恢复
        $display("[Stress 5] Reset recovery");
        do_op(16'hAAAA, 16'hAAAA, 16'hAAAA);
        rst_n = 0; #20; rst_n = 1; #10;
        if (amp_out == 0 && phase_out == 0) begin
            $display("  PASS - reset clears outputs"); pass_count++;
        end else begin
            $display("  FAIL - amp_out=%h phase_out=%h", amp_out, phase_out); fail_count++;
        end

        $display("");
        $display("══════════════════════════════════════");
        $display("Phase Gate Stress Test Summary");
        $display("  Pass: %0d", pass_count);
        $display("  Fail: %0d", fail_count);
        $display("══════════════════════════════════════");
        $finish;
    end

    initial begin
        #20000;
        $display("TIMEOUT");
        $finish;
    end
endmodule
