// NoC v2 Router — noc_v2_router
// 24-bit 量子 flit 支持 (Phase 0)
// ═══ PDK 约束: GlobalFoundries 22FDX ═══
// Vdd: 0.8V (范围 0.4-1.0V)
// 沟道长: 20 nm
// 目标频率: 2000 MHz
// 工艺类型: fdx
// 温度范围: -40°C ~ 125°C
`timescale 1ns/1ps

// === 24-bit 量子 Flit 格式 ===
// [23:22] 量子信道ID (0-3)
// [21:20] 协议类型 (00=QSQL 01=QTX 10=QVC 11=QPROTO)
// [19:15] 目的X  [14:10] 目的Y  (5bit 坐标)
// [9] VC标志  [8:0] 9-bit payload
// (FLIT_W = 24 is a per-module localparam, declared inside noc_v2_router;
//  declaring it at the top level collides with noc_v3_router.v during
//  multi-file regression. -- infra)

module noc_v2_router (
  input  wire        clk,
  input  wire        rst_n,
  input  wire [23:0] flit_in,
  input  wire        valid_in,
  output wire        ready_out,
  output reg  [23:0] flit_out_n,
  output reg  [23:0] flit_out_e,
  output reg  [23:0] flit_out_s,
  output reg  [23:0] flit_out_w,
  output wire        valid_n, valid_e, valid_s, valid_w,
  input  wire [4:0] local_x,
  input  wire [4:0] local_y
);

  wire [4:0] dst_x = flit_in[19:15];
  wire [4:0] dst_y = flit_in[14:10];
  wire [1:0] qchan = flit_in[23:22];
  wire [1:0] qtype = flit_in[21:20];

  wire go_e = (dst_x > local_x);
  wire go_w = (dst_x < local_x);
  wire go_n = (dst_y > local_y);
  wire go_s = (dst_y < local_y);

  assign valid_n = valid_in & go_n;
  assign valid_e = valid_in & go_e;
  assign valid_s = valid_in & go_s;
  assign valid_w = valid_in & go_w;
  assign ready_out = valid_n | valid_e | valid_s | valid_w;

  always_ff @(posedge clk or negedge rst_n) begin
    if (!rst_n) begin
      flit_out_n <= 0; flit_out_e <= 0;
      flit_out_s <= 0; flit_out_w <= 0;
    end else begin
      if (valid_n) flit_out_n <= flit_in;
      if (valid_e) flit_out_e <= flit_in;
      if (valid_s) flit_out_s <= flit_in;
      if (valid_w) flit_out_w <= flit_in;
    end
  end

endmodule : noc_v2_router