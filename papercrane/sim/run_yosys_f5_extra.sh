#!/bin/bash
# ═══════════════════════════════════════════════════════
# F5 补充: PCU Dispatcher + Collector 综合 (轻量模块)
# ═══════════════════════════════════════════════════════

set -e
OUT_DIR="synth_results"
mkdir -p "$OUT_DIR"

echo "═══════════════════════════════════════════════════════"
echo "F5 补充: pcu_dispatcher + pcu_collector 综合"
echo "═══════════════════════════════════════════════════════"

if ! command -v yosys &> /dev/null; then
    echo "[错误] yosys 未安装"
    exit 1
fi
yosys -V 2>&1 | head -1

# ── pcu_dispatcher ──
echo ""
echo "── 综合: pcu_dispatcher ──"
yosys -p "
    read_verilog -sv rtl/pcu_mesh/pcu_dispatcher.v
    hierarchy -check -top pcu_dispatcher
    proc; opt; fsm; opt
    setundef -zero
    flatten; opt
    synth -top pcu_dispatcher
    stat
" 2>&1 | grep -E "Number of (wires|wire bits|public wires|public wire bits|memories|memory bits|processes|cells)" > \
"$OUT_DIR/pcu_dispatcher_xilinx.log"
cat "$OUT_DIR/pcu_dispatcher_xilinx.log" | head -10

# ── pcu_collector ──
echo ""
echo "── 综合: pcu_collector ──"
yosys -p "
    read_verilog -sv rtl/pcu_mesh/pcu_collector.v
    hierarchy -check -top pcu_collector
    proc; opt; fsm; opt
    setundef -zero
    flatten; opt
    synth -top pcu_collector
    stat
" 2>&1 | grep -E "Number of (wires|wire bits|public wires|public wire bits|memories|memory bits|processes|cells)" > \
"$OUT_DIR/pcu_collector_xilinx.log"
cat "$OUT_DIR/pcu_collector_xilinx.log" | head -10

# ── pcu_mesh_top (含 dispatcher + collector + 4×4=16 PCU 子集) ──
# 256 完整实例 yosys 会超时, 这里综合 4×4=16 PCU 子网格用于校验线性扩展系数
echo ""
echo "── 综合: pcu_mesh_4x4 (16 PCU 子集) ──"
# 临时把 pcu_mesh_top 改成 4×4
sed 's/localparam N = 16;/localparam N = 4;/' rtl/pcu_mesh/pcu_mesh_top.v > /tmp/pcu_mesh_4x4.v || true
if [ -f /tmp/pcu_mesh_4x4.v ]; then
    yosys -p "
        read_verilog -sv /tmp/pcu_mesh_4x4.v
        read_verilog -sv rtl/pcu_mesh/pcu_tile.v
        read_verilog -sv rtl/pcu_mesh/pcu_dispatcher.v
        read_verilog -sv rtl/pcu_mesh/pcu_collector.v
        hierarchy -check -top pcu_mesh_top
        proc; opt; fsm; opt
        synth -top pcu_mesh_top
        stat
    " 2>&1 | grep -E "Number of (wires|wire bits|public wires|public wire bits|memories|memory bits|processes|cells)" > \
    "$OUT_DIR/pcu_mesh_4x4_xilinx.log"
    cat "$OUT_DIR/pcu_mesh_4x4_xilinx.log" | head -10
fi

echo ""
echo "═══════════════════════════════════════════════════════"
echo "F5 补充完成"
echo "═══════════════════════════════════════════════════════"
