#!/bin/bash
# ═══════════════════════════════════════════════════════
# F5: WeaveSummer 6 模块综合 (轻量版 - 快速)
# ═══════════════════════════════════════════════════════

set -e

OUT_DIR="synth_results"
mkdir -p "$OUT_DIR"

echo "═══════════════════════════════════════════════════════"
echo "F5: WeaveSummer 模块 Yosys 综合 (Xilinx 7-series)"
echo "═══════════════════════════════════════════════════════"

# 检查 yosys
if ! command -v yosys &> /dev/null; then
    echo "[错误] yosys 未安装"
    exit 1
fi
YOSYS_VER=$(yosys -V 2>&1 | head -1)
echo "✓ $YOSYS_VER"
echo ""

# 综合小模块 (phase_gate / moe_v2 / three_layer / noc_v2)
for MOD in phase_gate moe_v2 three_layer noc_v2; do
    case $MOD in
        noc_v2)      RTL="noc_v2_router.v"          ; TOP="noc_v2_router"          ;;
        phase_gate)  RTL="phase_gate_unit.v"        ; TOP="phase_gate_unit"        ;;
        moe_v2)      RTL="moe_router_v2.v"          ; TOP="moe_router_v2"          ;;
        three_layer) RTL="three_layer_cog_router.v" ; TOP="three_layer_cog_router" ;;
    esac

    if [ ! -f "$RTL" ]; then
        echo "  ✗ 缺少 $RTL"
        continue
    fi
    echo "── 综合: $MOD ──"

    # 综合并提取 cell 统计
    yosys -p "read_verilog -sv $RTL; hierarchy -check -top $TOP; synth -top $TOP; stat" 2>&1 | \
        grep -E "Number of (wires|wire bits|public wires|public wire bits|memories|memory bits|processes|cells)" > \
        "$OUT_DIR/${MOD}_xilinx.log"
    cat "$OUT_DIR/${MOD}_xilinx.log" | head -10
    echo ""
done

# eMRAM v2: 单独综合 (使用 emram_v2_ctrl_synth.v 排除大型 memory)
echo "── 综合: emram_v2 (控制逻辑) ──"
yosys -p "
    read_verilog -sv emram_v2_ctrl_synth.v
    hierarchy -check -top emram_v2_ctrl
    proc; opt; fsm; opt
    setundef -zero
    flatten; opt
    synth -top emram_v2_ctrl
    stat
" 2>&1 | grep -E "Number of (wires|wire bits|public wires|public wire bits|memories|memory bits|processes|cells)" > \
"$OUT_DIR/emram_v2_xilinx.log"
cat "$OUT_DIR/emram_v2_xilinx.log" | head -10
echo ""

# PCU Tile (单 PCU)
echo "── 综合: pcu_tile (单 PCU 单元) ──"
yosys -p "
    read_verilog -sv rtl/pcu_mesh/pcu_tile.v
    hierarchy -check -top pcu_tile
    proc; opt; fsm; opt
    synth -top pcu_tile
    stat
" 2>&1 | grep -E "Number of (wires|wire bits|public wires|public wire bits|memories|memory bits|processes|cells)" > \
"$OUT_DIR/pcu_tile_xilinx.log"
cat "$OUT_DIR/pcu_tile_xilinx.log" | head -10
echo ""

# weave_top 顶层 (注意: weave_top 引用了 pcu_mesh_top, 后者引用 pcu_tile/dispatcher/collector)
# eMRAM 排除大 memory 用 emram_v2_ctrl_synth.v
echo "── 综合: weave_top (顶层 6 模块联动) ──"
yosys -p "
    read_verilog -sv \
        weave_top.v \
        three_layer_cog_router.v \
        moe_router_v2.v \
        phase_gate_unit.v \
        noc_v2_router.v \
        rtl/pcu_mesh/pcu_tile.v \
        rtl/pcu_mesh/pcu_dispatcher.v \
        rtl/pcu_mesh/pcu_collector.v \
        rtl/pcu_mesh/pcu_mesh_top.v \
        emram_v2_ctrl_synth.v
    hierarchy -check -top weave_top
    proc; opt; fsm; opt
    flatten; opt
    synth -top weave_top
    stat
" 2>&1 | grep -E "Number of (wires|wire bits|public wires|public wire bits|memories|memory bits|processes|cells)" > \
"$OUT_DIR/weave_top_xilinx.log"
cat "$OUT_DIR/weave_top_xilinx.log" | head -10
echo ""

echo "═══════════════════════════════════════════════════════"
echo "F5 综合完成 — 所有日志: $OUT_DIR/"
echo "═══════════════════════════════════════════════════════"
