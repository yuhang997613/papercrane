// ═══════════════════════════════════════════════════════
// WeaveSummer 顶层集成 — weave_top
// 融合 6 个核心模块: ThreeLayer + MoE + NoC + eMRAM + PhaseGate + PCU_Mesh
// ═══ PDK 约束: GlobalFoundries 22FDX ═══
// Vdd: 0.8V  目标频率: 2000 MHz  工艺: fdx
// ═══════════════════════════════════════════════════════
`timescale 1ns/1ps

module weave_top (
  // 时钟 / 复位
  input  wire        clk,
  input  wire        rst_n,

  // 任务输入接口
  input  wire [255:0] task_features,
  input  wire [15:0]  task_difficulty,
  input  wire [15:0]  time_budget_ms,
  input  wire         task_valid,

  // eMRAM 主机接口
  input  wire [31:0]  mem_wdata,
  output wire [31:0]  mem_rdata,
  input  wire         mem_wen, mem_ren,
  input  wire [31:0]  mem_addr,

  // NoC 网格坐标
  input  wire [4:0]   noc_local_x,
  input  wire [4:0]   noc_local_y,

  // PCU Mesh 主机接口
  input  wire         pcu_task_valid,
  input  wire [4:0]   pcu_task_opcode,
  input  wire [15:0]  pcu_task_operand_a,
  input  wire [15:0]  pcu_task_operand_b,
  input  wire [7:0]   pcu_task_target_pcu,
  output wire         pcu_task_ready,
  input  wire [7:0]   pcu_query_pcu_id,
  output wire [31:0]  pcu_query_result,
  output wire         pcu_query_valid,
  output wire [8:0]   pcu_done_count,

  // 顶层输出
  output wire [1:0]   selected_layer,   // 0=L1, 1=L2, 2=L3
  output wire         layer1_active, layer2_active, layer3_active,
  output wire [7:0]   confidence,
  output wire         task_done,

  // 调试
  output wire [3:0]   moe_top_k_0,
  output wire [3:0]   moe_top_k_1,
  output wire [3:0]   mem_region_id,
  output wire [23:0]  noc_flit_out_n
);

  // ─────────────────────────────────────────────
  // 1. 三层认知路由 — 决策层
  // ─────────────────────────────────────────────
  three_layer_cog_router u_three_layer (
    .clk(clk), .rst_n(rst_n),
    .features(task_features),
    .task_difficulty(task_difficulty),
    .time_budget_ms(time_budget_ms),
    .valid_in(task_valid),
    .selected_layer(selected_layer),
    .layer1_active(layer1_active),
    .layer2_active(layer2_active),
    .layer3_active(layer3_active),
    .confidence(confidence),
    .valid_out(task_done)
  );

  // ─────────────────────────────────────────────
  // 2. MoE v2 — 专家路由 (L1 反射 / 共享)
  // ─────────────────────────────────────────────
  moe_router_v2 u_moe (
    .clk(clk), .rst_n(rst_n),
    .features(task_features),
    .valid_in(task_valid),
    .expert_weights(),
    .top_k_0(moe_top_k_0),
    .top_k_1(moe_top_k_1),
    .valid_out()
  );

  // ─────────────────────────────────────────────
  // 3. NoC v2 — 片上网络路由 (L2 认知)
  // ─────────────────────────────────────────────
  wire [23:0] flit_in;
  wire        valid_in;
  assign flit_in = task_features[23:0];
  assign valid_in = task_valid & layer2_active;

  noc_v2_router u_noc (
    .clk(clk), .rst_n(rst_n),
    .flit_in(flit_in),
    .valid_in(valid_in),
    .ready_out(),
    .flit_out_n(noc_flit_out_n),
    .flit_out_e(),
    .flit_out_s(),
    .flit_out_w(),
    .valid_n(), .valid_e(), .valid_s(), .valid_w(),
    .local_x(noc_local_x),
    .local_y(noc_local_y)
  );

  // ─────────────────────────────────────────────
  // 4. eMRAM v2 — 持久化存储 (L2 认知共享)
  // ─────────────────────────────────────────────
  emram_v2_ctrl u_emram (
    .clk(clk), .rst_n(rst_n),
    .addr(mem_addr),
    .wdata(mem_wdata),
    .rdata(mem_rdata),
    .wen(mem_wen),
    .ren(mem_ren),
    .ready(),
    .region_id(mem_region_id)
  );

  // ─────────────────────────────────────────────
  // 5. Phase Gate — 相位精修 (L3 元认知)
  // ─────────────────────────────────────────────
  phase_gate_unit u_phase (
    .clk(clk), .rst_n(rst_n),
    .amp_in(task_features[15:0]),
    .phase_in(task_features[31:16]),
    .phase_delta({4'd0, task_difficulty[11:0]}),
    .en(task_valid & layer3_active),
    .amp_out(),
    .phase_out()
  );

  // ─────────────────────────────────────────────
  // 6. PCU Mesh — 256 PCU 算力池 (任务派发与结果回收)
  // ─────────────────────────────────────────────
  // 始终在线 (无 power gating), 由主机通过 pcu_* 接口直接控制
  pcu_mesh_top u_pcu_mesh (
    .clk(clk), .rst_n(rst_n),
    .task_valid_in(pcu_task_valid),
    .task_opcode(pcu_task_opcode),
    .task_operand_a(pcu_task_operand_a),
    .task_operand_b(pcu_task_operand_b),
    .task_target_pcu(pcu_task_target_pcu),
    .task_ready(pcu_task_ready),
    .query_pcu_id(pcu_query_pcu_id),
    .query_result(pcu_query_result),
    .query_valid(pcu_query_valid),
    .done_count(pcu_done_count),
    .submesh_id_island(4'd0),
    .submesh_power_good()
  );

endmodule : weave_top
