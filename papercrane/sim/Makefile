# ═══════════════════════════════════════════════════════
# WeaveSummer — FPGA 构建 Makefile
# 用法:
#   make help            显示帮助
#   make sim             运行 iverilog 仿真
#   make synth           Yosys 资源估算 (WSL)
#   make vivado          Vivado 综合+实现+比特流
#   make vivado BOARD=basys3  指定板级
#   make program         烧录到板子
#   make clean           清理输出
# ═══════════════════════════════════════════════════════

# 配置
BOARD ?= arty_a7
TOP   = weave_top
PROJ  = vivado_proj
OUT   = vivado_output

VIVADO  = vivado
IVERILOG = iverilog
VVP     = vvp
YOSYS   = yosys

.PHONY: help sim synth vivado program clean all

# 默认目标
all: help

help:
	@echo "═══════════════════════════════════════════════════════"
	@echo "  WeaveSummer FPGA Build System"
	@echo "═══════════════════════════════════════════════════════"
	@echo ""
	@echo "Targets:"
	@echo "  make sim                  Run Icarus regression tests"
	@echo "  make synth                Run Yosys resource estimation"
	@echo "  make vivado [BOARD=...]   Vivado synth+impl+bitstream"
	@echo "  make program              Program board with .bit"
	@echo "  make clean                Clean build outputs"
	@echo ""
	@echo "Boards: arty_a7 (default) | basys3 | nexys_a7"
	@echo ""
	@echo "Examples:"
	@echo "  make sim"
	@echo "  make vivado BOARD=basys3"
	@echo "  make program"

# ─── 仿真 ───
sim:
	@echo "Running iverilog regression tests..."
	bash run_regression.sh

# ─── Yosys 综合 (WSL) ───
synth:
	@echo "Running Yosys synthesis..."
	wsl bash -c "cd $$(pwd | sed 's|\\|/|g' | sed 's|^/c|/mnt/c|') && \
		yosys -p 'read_verilog -sv $(TOP).v three_layer_cog_router.v moe_router_v2.v phase_gate_unit.v noc_v2_router.v emram_v2_ctrl_synth.v; \
		hierarchy -check -top $(TOP); proc; opt; fsm; opt; \
		synth_xilinx -top $(TOP); stat -tech xilinx' \
		> synth_results/$(TOP)_xilinx.log 2>&1"
	@echo "✓ Done. Log: synth_results/$(TOP)_xilinx.log"

# ─── Vivado 流程 ───
vivado:
	@echo "Running Vivado full flow for $(BOARD)..."
	$(VIVADO) -mode batch -source vivado_run_all.tcl -tclargs $(BOARD) -notrace

vivado-create:
	$(VIVADO) -mode batch -source vivado_create_project.tcl -tclargs $(BOARD) -notrace

vivado-synth-impl:
	$(VIVADO) -mode batch -source vivado_synth_impl.tcl -notrace

# ─── 烧录 ───
program:
	@if [ ! -f $(OUT)/$(TOP).bit ]; then \
		echo "ERROR: $(OUT)/$(TOP).bit not found, run 'make vivado' first"; \
		exit 1; \
	fi
	$(VIVADO) -mode batch -source vivado_program.tcl -tclargs $(OUT)/$(TOP).bit -notrace

# ─── 清理 ───
clean:
	rm -rf $(PROJ) $(OUT)
	rm -rf build/*.vvp build/*.log
	rm -f *.vcd
	@echo "✓ Cleaned"

cleanall: clean
	rm -rf synth_results/*.log
	@echo "✓ Cleaned all"
