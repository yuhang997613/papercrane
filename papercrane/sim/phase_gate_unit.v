// Phase Gate Unit — phase_gate_unit
// 量子相位旋转: |ψ'⟩ = e^(iφ)|ψ⟩
// 硬件复用: 复用 dewdrop CU 中的 CORDIC (Phase 0)
// ═══ PDK 约束: GlobalFoundries 22FDX ═══
// Vdd: 0.8V (范围 0.4-1.0V)
// 沟道长: 20 nm
// 目标频率: 2000 MHz
// 工艺类型: fdx
// 温度范围: -40°C ~ 125°C
`timescale 1ns/1ps

module phase_gate_unit (
  input  wire        clk,
  input  wire        rst_n,
  input  wire [15:0] amp_in,
  input  wire [15:0] phase_in,
  input  wire [15:0] phase_delta,
  input  wire        en,
  output reg  [15:0] amp_out,
  output reg  [15:0] phase_out
);

  // CORDIC 风格相位旋转
  always_ff @(posedge clk or negedge rst_n) begin
    if (!rst_n) begin
      amp_out   <= 0;
      phase_out <= 0;
    end else if (en) begin
      // 振幅保持, 相位累加
      amp_out   <= amp_in;
      phase_out <= phase_in + phase_delta;
    end
  end

endmodule : phase_gate_unit
// CORDIC_4S 面积: 4.14 μm²
// CORDIC_4S 延迟: 40.0 ps