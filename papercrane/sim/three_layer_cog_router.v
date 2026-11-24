// Three-Layer Cognitive Router — three_layer_cog_router
// L1 Reflexive / L2 Deliberative / L3 Meta-cognitive (Phase 4)
// ═══ PDK 约束: GlobalFoundries 22FDX ═══
// Vdd: 0.8V (范围 0.4-1.0V)
// 沟道长: 20 nm
// 目标频率: 2000 MHz
// 工艺类型: fdx
// 温度范围: -40°C ~ 125°C
`timescale 1ns/1ps

module three_layer_cog_router (
  input  wire        clk,
  input  wire        rst_n,
  input  wire [255:0] features,
  input  wire [15:0]  task_difficulty,    // Q0.8
  input  wire [15:0]  time_budget_ms,     // Q8.0
  input  wire         valid_in,
  output reg  [1:0]   selected_layer,
  output reg          layer1_active, layer2_active, layer3_active,
  output reg  [7:0]   confidence,
  output wire         valid_out
);

  // 层选择决策
  // L1 反射: 短时间 (紧急) 优先, 无论难度
  // L2 推理: 中等难度, 充足时间
  // L3 元认知: 高难度, 充足时间 (深度反思)
  always_comb begin
    selected_layer = 2'd1;  // 默认 L2
    if (task_difficulty > 16'd180)        // > 0.7 高难度
      selected_layer = (time_budget_ms < 16'd50) ? 2'd0 : 2'd2;
    else if (time_budget_ms < 16'd50)
      selected_layer = 2'd0;  // L1 反射层
  end

  always_ff @(posedge clk or negedge rst_n) begin
    if (!rst_n) begin
      layer1_active <= 0; layer2_active <= 0; layer3_active <= 0;
      confidence <= 0;
    end else if (valid_in) begin
      layer1_active <= (selected_layer == 2'd0);
      layer2_active <= (selected_layer == 2'd1);
      layer3_active <= (selected_layer == 2'd2);
      // 置信度 = 1/|features| 简化
      confidence <= 8'd128;
    end
  end

  assign valid_out = valid_in;
endmodule : three_layer_cog_router