// eMRAM v2 Controller — emram_v2_ctrl (SYNTH-ONLY VERSION)
// 仅综合控制逻辑, 排除大型 memory 声明 (用于资源估算)
// 完整版见 emram_v2_ctrl.v
// ═══ PDK 约束: GlobalFoundries 22FDX ═══
`timescale 1ns/1ps

module emram_v2_ctrl (
  input  wire        clk,
  input  wire        rst_n,
  input  wire [31:0] addr,
  input  wire [31:0] wdata,
  output reg  [31:0] rdata,
  input  wire        wen,
  input  wire        ren,
  output wire        ready,
  output wire [3:0]  region_id
);

  // Memory 黑盒 (8 个区域)
  reg [31:0] rdata_q0, rdata_q1, rdata_q2, rdata_q3;
  reg [31:0] rdata_q4, rdata_q5, rdata_q6, rdata_q7;

  // 区域选择 (addr[31:24] 唯一前缀)
  wire sel_q0 = (addr[31:24] == 8'h10);
  wire sel_q1 = (addr[31:24] == 8'h11);
  wire sel_q2 = (addr[31:24] == 8'h12);
  wire sel_q3 = (addr[31:24] == 8'h13);
  wire sel_q4 = (addr[31:24] == 8'h14);
  wire sel_q5 = (addr[31:24] == 8'h15);
  wire sel_q6 = (addr[31:24] == 8'h16);
  wire sel_q7 = (addr[31:24] == 8'h17);

  // 读控制 (MUX)
  always_ff @(posedge clk or negedge rst_n) begin
    if (!rst_n) begin
      rdata <= 0;
    end else if (ren) begin
      case (1'b1)
        sel_q0: rdata <= rdata_q0;
        sel_q1: rdata <= rdata_q1;
        sel_q2: rdata <= rdata_q2;
        sel_q3: rdata <= rdata_q3;
        sel_q4: rdata <= rdata_q4;
        sel_q5: rdata <= rdata_q5;
        sel_q6: rdata <= rdata_q6;
        sel_q7: rdata <= rdata_q7;
        default: rdata <= 32'h0;
      endcase
    end
  end

  // 写控制 (简化为寄存器跟踪)
  always_ff @(posedge clk or negedge rst_n) begin
    if (!rst_n) begin
      rdata_q0 <= 0; rdata_q1 <= 0; rdata_q2 <= 0; rdata_q3 <= 0;
      rdata_q4 <= 0; rdata_q5 <= 0; rdata_q6 <= 0; rdata_q7 <= 0;
    end else if (wen) begin
      if (sel_q0) rdata_q0 <= wdata;
      if (sel_q1) rdata_q1 <= wdata;
      if (sel_q2) rdata_q2 <= wdata;
      if (sel_q3) rdata_q3 <= wdata;
      if (sel_q4) rdata_q4 <= wdata;
      if (sel_q5) rdata_q5 <= wdata;
      if (sel_q6) rdata_q6 <= wdata;
      if (sel_q7) rdata_q7 <= wdata;
    end
  end

  assign ready = 1'b1;
  assign region_id = addr[27:24];
endmodule : emram_v2_ctrl
