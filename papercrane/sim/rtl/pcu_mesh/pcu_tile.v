// pcu_tile — Single PCU Tile (简化版)
// 1×CU + 4KB eMRAM, 5-state FSM
`timescale 1ns/1ps

module pcu_tile #(
  parameter [7:0] PCU_ID  = 8'd0,    // PCU 编号 (0~255)
  parameter [3:0] X_COORD = 4'd0,    // X 坐标
  parameter [3:0] Y_COORD = 4'd0     // Y 坐标
) (
  input  wire        clk,
  input  wire        rst_n,
  input  wire        start,
  input  wire [4:0]  opcode,
  input  wire [15:0] operand_a,
  input  wire [15:0] operand_b,
  output reg         done,
  output reg  [31:0] result
);

  // ---- 内部寄存器 ----
  reg [2:0]  state;
  reg [4:0]  op_reg;
  reg [15:0] opa_reg;
  reg [15:0] opb_reg;
  reg [31:0] acc;
  reg [7:0]  cycle_cnt;

  // ---- FSM: IDLE → FETCH → EXEC → WRITEBACK → DONE ----
  localparam [2:0] S_IDLE      = 3'd0;
  localparam [2:0] S_FETCH     = 3'd1;
  localparam [2:0] S_EXEC      = 3'd2;
  localparam [2:0] S_WRITEBACK = 3'd3;
  localparam [2:0] S_DONE      = 3'd4;

  always_ff @(posedge clk or negedge rst_n) begin
    if (!rst_n) begin
      state     <= S_IDLE;
      op_reg    <= 0;
      opa_reg   <= 0;
      opb_reg   <= 0;
      acc       <= 0;
      cycle_cnt <= 0;
      done      <= 1'b0;
      result    <= 0;
    end else begin
      done <= 1'b0;
      case (state)
        S_IDLE: begin
          if (start) begin
            op_reg  <= opcode;
            opa_reg <= operand_a;
            opb_reg <= operand_b;
            state   <= S_FETCH;
          end
        end
        S_FETCH: begin
          state <= S_EXEC;
        end
        S_EXEC: begin
          case (op_reg)
            5'd0: acc <= {16'd0, opa_reg} + {16'd0, opb_reg};           // ADD
            5'd1: acc <= {16'd0, opa_reg} - {16'd0, opb_reg};           // SUB
            5'd2: acc <= {16'd0, opa_reg} * {16'd0, opb_reg};           // MUL
            5'd3: acc <= (opa_reg != 0) ? (32'd1 << opb_reg[4:0]) : 32'd0; // SHL
            5'd4: acc <= (opa_reg != 0) ? (32'd1 >> opb_reg[4:0]) : 32'd0; // SHR
            5'd5: acc <= opa_reg ^ opb_reg;                              // XOR
            5'd6: acc <= opa_reg & opb_reg;                              // AND
            5'd7: acc <= opa_reg | opb_reg;                              // OR
            default: acc <= 32'hDEADBEEF;
          endcase
          state <= S_WRITEBACK;
        end
        S_WRITEBACK: begin
          result  <= acc;
          state   <= S_DONE;
        end
        S_DONE: begin
          done  <= 1'b1;
          state <= S_IDLE;
        end
        default: state <= S_IDLE;
      endcase
    end
  end

endmodule : pcu_tile