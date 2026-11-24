#!/bin/bash
# ═══════════════════════════════════════════════════════
# Yosys 资源估算 - WeaveSummer 5 个量子模块
# 估算 LUT/FF/BRAM/DSP 资源
# ═══════════════════════════════════════════════════════

set -e

echo "═══════════════════════════════════════════════════════"
echo "Yosys 资源估算 - WeaveSummer 量子模块"
echo "═══════════════════════════════════════════════════════"

# 检查 yosys
if ! command -v yosys &> /dev/null; then
    echo "yosys 未安装, 正在安装..."
    sudo apt-get install -y yosys
fi
YOSYS_VER=$(yosys -V 2>&1 | head -1)
echo "✓ $YOSYS_VER"
echo ""

OUT_DIR="synth_results"
mkdir -p "$OUT_DIR"

# 5 个模块综合
for MODULE in emram_v2 noc_v2 phase_gate moe_v2 three_layer; do
    echo ""
    echo "┌── 综合: $MODULE ──"
    RTL_FILE="${MODULE_NAME_MAP[$MODULE]}.v"
    case $MODULE in
        emram_v2)    RTL_FILE="emram_v2_ctrl.v" ;;
        noc_v2)      RTL_FILE="noc_v2_router.v" ;;
        phase_gate)  RTL_FILE="phase_gate_unit.v" ;;
        moe_v2)      RTL_FILE="moe_router_v2.v" ;;
        three_layer) RTL_FILE="three_layer_cog_router.v" ;;
    esac

    if [ ! -f "$RTL_FILE" ]; then
        echo "│ [跳过] RTL 不存在: $RTL_FILE"
        continue
    fi

    # 顶层模块名
    case $MODULE in
        emram_v2)    TOP="emram_v2_ctrl" ;;
        noc_v2)      TOP="noc_v2_router" ;;
        phase_gate)  TOP="phase_gate_unit" ;;
        moe_v2)      TOP="moe_router_v2" ;;
        three_layer) TOP="three_layer_cog_router" ;;
    esac

    yosys -p "
        read_verilog -sv $RTL_FILE
        hierarchy -check -top $TOP
        synth -top $TOP
        stat
    " 2>&1 | tee "$OUT_DIR/${MODULE}_synth.log" | grep -E "(Number of|wires|wire bits|public wires|public wire bits|memories|memory bits|processes|cells)" | head -20

    echo "│ 完整日志: $OUT_DIR/${MODULE}_synth.log"
    echo "└──"
done

echo ""
echo "═══════════════════════════════════════════════════════"
echo "所有综合日志: $OUT_DIR/"
echo "═══════════════════════════════════════════════════════"
