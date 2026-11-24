#!/bin/bash
# Yosys 资源估算 - 优化版 (跳过大型 memory, 专注逻辑估算)

set -e

OUT_DIR="synth_results"
mkdir -p "$OUT_DIR"

# 处理非 eMRAM 模块 (小型模块, 快速综合)
for MODULE in phase_gate moe_v2 three_layer noc_v2; do
    echo ""
    echo "═══ 综合: $MODULE ═══"
    case $MODULE in
        noc_v2)      RTL="noc_v2_router.v"           ; TOP="noc_v2_router"           ;;
        phase_gate)  RTL="phase_gate_unit.v"         ; TOP="phase_gate_unit"         ;;
        moe_v2)      RTL="moe_router_v2.v"           ; TOP="moe_router_v2"           ;;
        three_layer) RTL="three_layer_cog_router.v"  ; TOP="three_layer_cog_router"  ;;
    esac

    yosys -q -p "
        read_verilog -sv $RTL
        hierarchy -check -top $TOP
        proc; opt; fsm; opt; memory; opt
        synth -top $TOP
        stat
    " 2>&1 | tee "$OUT_DIR/${MODULE}_synth.log" | \
    grep -E "(Printing statistics|=== design hierarchy ===|\\\$_|wires|wire bits|memories|memory bits|processes|cells)" | head -20
    echo ""
done

# eMRAM v2: 只综合控制逻辑 (排除大型 memory)
echo ""
echo "═══ 综合: emram_v2 (逻辑部分, 排除 memory) ═══"
yosys -q -p "
    read_verilog -sv emram_v2_ctrl.v
    hierarchy -check -top emram_v2_ctrl
    proc; opt; fsm; opt

    # 排除大型 memory 综合
    setundef -zero
    memory_bram; opt
    memory_collect
    flatten; opt
    synth -top emram_v2_ctrl -run :map_cells
    stat
" 2>&1 | tee "$OUT_DIR/emram_v2_synth.log" | \
    grep -E "(Printing statistics|=== design hierarchy ===|\\\$_|wires|wire bits|cells|sequential|combinational)" | head -20

echo ""
echo "═══════════════════════════════════════════════════════"
echo "所有综合日志: $OUT_DIR/"
echo "═══════════════════════════════════════════════════════"
