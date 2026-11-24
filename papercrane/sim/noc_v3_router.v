// ═══════════════════════════════════════════════════════
// NoC v3 Router — noc_v3_router
// 5 端口 (N/S/E/W/Local) + XY 维序路由 + 信用反压
// ═══ PDK 约束: GlobalFoundries 22FDX ═══
// Vdd: 0.8V  目标频率: 2000 MHz  工艺: fdx
// ═══════════════════════════════════════════════════════
// 24-bit Flit 格式:
//   [23:22] 量子信道 ID (0-3)
//   [21:20] 协议类型  (00=QSQL 01=QTX 10=QVC 11=QPROTO)
//   [19:15] 目的 X    (5-bit 坐标)
//   [14:10] 目的 Y    (5-bit 坐标)
//   [9]     VC 标志
//   [8:0]   9-bit payload
// ═══════════════════════════════════════════════════════
`timescale 1ns/1ps

// (FLIT_W = 24 is declared inside noc_v3_router; top-level declaration
//  here would collide with noc_v2_router.v during multi-file regression. -- infra)

localparam N_DIR  = 2'd0;  // North
localparam E_DIR  = 2'd1;  // East
localparam S_DIR  = 2'd2;  // South
localparam W_DIR  = 2'd3;  // West
localparam L_DIR  = 2'd0;  // Local (与 North 复用编址, 路由到本节点)

module noc_v3_router (
  // 系统
  input  wire        clk,
  input  wire        rst_n,

  // ─── 注入端口 (Local CPU/Host) ───
  input  wire [23:0] flit_in,
  input  wire        valid_in,
  output wire        ready_out,

  // ─── 4 方向网格端口 (mesh links) ───
  // 接收 (from neighbors)
  input  wire [23:0] flit_rx_n, flit_rx_e, flit_rx_s, flit_rx_w,
  input  wire        valid_rx_n, valid_rx_e, valid_rx_s, valid_rx_w,
  output wire        ready_tx_n, ready_tx_e, ready_tx_s, ready_tx_w,

  // ─── 5 方向输出 (to neighbors + local) ───
  output reg  [23:0] flit_out_n, flit_out_e, flit_out_s, flit_out_w,
  output reg  [23:0] flit_out_local,
  output wire        valid_n, valid_e, valid_s, valid_w, valid_local,

  // 节点坐标 (来自配置寄存器)
  input  wire [4:0]  local_x,
  input  wire [4:0]  local_y
);

  // ─────────────────────────────────────────
  // 路由方向判定 (XY 维序, 无冲突)
  // X 维优先: 东西方向先走, X 相同再走南北
  // X、Y 都相同: 走 Local
  // ─────────────────────────────────────────
  wire [4:0] dst_x = flit_in[19:15];
  wire [4:0] dst_y = flit_in[14:10];
  wire [1:0] qchan = flit_in[23:22];
  wire [1:0] qtype = flit_in[21:20];

  // 路由决策
  wire hit_local = (dst_x == local_x) && (dst_y == local_y);
  wire go_e = (dst_x > local_x) && !hit_local;  // X 维优先
  wire go_w = (dst_x < local_x) && !hit_local;  // X 维优先
  wire go_n = (dst_x == local_x) && (dst_y > local_y);
  wire go_s = (dst_x == local_x) && (dst_y < local_y);
  wire go_local = hit_local;

  // 路由选择 (一周期内, 单向)
  reg [2:0] route_sel;
  always_comb begin
    casez ({go_e, go_w, go_n, go_s, go_local})
      5'b1????: route_sel = E_DIR;
      5'b01???: route_sel = W_DIR;
      5'b001??: route_sel = N_DIR;
      5'b0001?: route_sel = S_DIR;
      5'b00001: route_sel = L_DIR;
      default:  route_sel = 3'd0;  // no route
    endcase
  end

  // ─────────────────────────────────────────
  // 信用反压 (每个下游 1-bit credit)
  // credit=1 表示下游有 1 槽位可接收
  // ─────────────────────────────────────────
  reg credit_n, credit_e, credit_s, credit_w, credit_local;
  wire can_send_n     = credit_n     & go_n;
  wire can_send_e     = credit_e     & go_e;
  wire can_send_s     = credit_s     & go_s;
  wire can_send_w     = credit_w     & go_w;
  wire can_send_local = credit_local & go_local;

  // ready_out: 任一方向有 credit 且有匹配路由
  assign ready_out = can_send_n | can_send_e | can_send_s | can_send_w | can_send_local;

  // valid: 仅在成功路由时有效
  assign valid_n     = valid_in & can_send_n;
  assign valid_e     = valid_in & can_send_e;
  assign valid_s     = valid_in & can_send_s;
  assign valid_w     = valid_in & can_send_w;
  assign valid_local = valid_in & can_send_local;

  // ─────────────────────────────────────────
  // 注入端口 → flit 寄存 (异步复位, 双条件)
  // ─────────────────────────────────────────
  always @(posedge clk or negedge rst_n) begin : flit_reg
    if (rst_n == 1'b0) begin
      flit_out_n <= 24'd0;
      flit_out_e <= 24'd0;
      flit_out_s <= 24'd0;
      flit_out_w <= 24'd0;
      flit_out_local <= 24'd0;
    end else begin
      if (valid_n)     flit_out_n     <= flit_in;
      if (valid_e)     flit_out_e     <= flit_in;
      if (valid_s)     flit_out_s     <= flit_in;
      if (valid_w)     flit_out_w     <= flit_in;
      if (valid_local) flit_out_local <= flit_in;
    end
  end

  // ─────────────────────────────────────────
  // 邻居 credit 输出 (供上游反压)
  // 始终 ready (FIFO 在邻居侧)
  // ─────────────────────────────────────────
  assign ready_tx_n = 1'b1;
  assign ready_tx_e = 1'b1;
  assign ready_tx_s = 1'b1;
  assign ready_tx_w = 1'b1;

  // ─────────────────────────────────────────
  // 接收侧 credit 初始化 (假设邻居有 1 槽)
  // 实际可由邻居 ready_tx_* 反压
  // ─────────────────────────────────────────
  initial begin
    credit_n = 1'b1; credit_e = 1'b1;
    credit_s = 1'b1; credit_w = 1'b1;
    credit_local = 1'b1;
  end

endmodule : noc_v3_router
