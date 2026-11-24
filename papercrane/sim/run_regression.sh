#!/bin/bash
# ═══════════════════════════════════════════════════════
# WeaveSummer 统一测试运行器
# 包含: 基本测试 + 压力测试 + 回归测试
# ═══════════════════════════════════════════════════════

set -e

OUT_DIR="build"
RTL_DIR="."

mkdir -p "$OUT_DIR"

# 模块列表 — 全部基本功能测试
MODULES=("emram_v2" "noc_v2" "noc_v3" "phase_gate" "moe_v2" "three_layer" "weave_top" "pcu_mesh")

# 压力测试列表 (额外) — 包含 F1/F2 PCU Mesh 压力
STRESS=("three_layer_stress" "emram_v2_stress" "moe_v2_stress" "noc_v2_stress" "phase_gate_stress" "pcu_mesh_stress")

# RTL 文件映射
declare -A RTL_FILES
RTL_FILES[emram_v2]="emram_v2_ctrl.v"
RTL_FILES[noc_v2]="noc_v2_router.v"
RTL_FILES[noc_v3]="noc_v3_router.v"
RTL_FILES[phase_gate]="phase_gate_unit.v"
RTL_FILES[moe_v2]="moe_router_v2.v"
RTL_FILES[three_layer]="three_layer_cog_router.v"
RTL_FILES[weave_top]="weave_top.v three_layer_cog_router.v moe_router_v2.v phase_gate_unit.v noc_v2_router.v emram_v2_ctrl.v"
RTL_FILES[three_layer_stress]="three_layer_cog_router.v"
RTL_FILES[emram_v2_stress]="emram_v2_ctrl.v"
RTL_FILES[moe_v2_stress]="moe_router_v2.v"
RTL_FILES[noc_v2_stress]="noc_v2_router.v"
RTL_FILES[phase_gate_stress]="phase_gate_unit.v"
# F1/F2: PCU Mesh 需要 4 个 RTL 模块
RTL_FILES[pcu_mesh]="rtl/pcu_mesh/pcu_tile.v rtl/pcu_mesh/pcu_dispatcher.v rtl/pcu_mesh/pcu_collector.v rtl/pcu_mesh/pcu_mesh_top.v"
RTL_FILES[pcu_mesh_stress]="rtl/pcu_mesh/pcu_tile.v rtl/pcu_mesh/pcu_dispatcher.v rtl/pcu_mesh/pcu_collector.v rtl/pcu_mesh/pcu_mesh_top.v"

declare -A TOPS
TOPS[emram_v2]="emram_v2_ctrl"
TOPS[noc_v2]="noc_v2_router"
TOPS[noc_v3]="noc_v3_router"
TOPS[phase_gate]="phase_gate_unit"
TOPS[moe_v2]="moe_router_v2"
TOPS[three_layer]="three_layer_cog_router"
TOPS[weave_top]="weave_top"
TOPS[three_layer_stress]="three_layer_cog_router"
TOPS[emram_v2_stress]="emram_v2_ctrl"
TOPS[moe_v2_stress]="moe_router_v2"
TOPS[noc_v2_stress]="noc_v2_router"
TOPS[phase_gate_stress]="phase_gate_unit"
TOPS[pcu_mesh]="pcu_mesh_top"
TOPS[pcu_mesh_stress]="pcu_mesh_top"

echo "═══════════════════════════════════════════════════════"
echo "WeaveSummer 统一测试运行器 (回归测试套件)"
echo "═══════════════════════════════════════════════════════"
echo ""

# 检查 iverilog
if ! command -v iverilog &> /dev/null; then
    echo "[错误] iverilog 未安装"
    exit 1
fi
echo "✓ Icarus Verilog $(iverilog -V 2>&1 | head -1)"
echo ""

# 运行所有测试
TOTAL_PASS=0
TOTAL_FAIL=0
TOTAL_TESTS=0

run_test() {
    local name=$1
    local tb=$2
    local rtl=$3
    local top=$4

    echo "┌── 测试: $name ──"
    if [ ! -f "$tb" ]; then
        echo "│ [跳过] 测试台文件不存在: $tb"
        return
    fi
    # 检查所有 RTL 文件存在
    local rtl_file
    for rtl_file in $rtl; do
        if [ ! -f "$rtl_file" ]; then
            echo "│ [跳过] RTL 文件不存在: $rtl_file"
            return
        fi
    done

    iverilog -g2012 -o "$OUT_DIR/${name}.vvp" "$tb" $rtl 2>&1 | head -5
    if [ ! -f "$OUT_DIR/${name}.vvp" ]; then
        echo "│ [失败] 编译错误"
        TOTAL_FAIL=$((TOTAL_FAIL + 1))
        echo "└──"
        return
    fi

    local output
    output=$(vvp "$OUT_DIR/${name}.vvp" 2>&1)
    echo "$output" > "$OUT_DIR/${name}.log"

    # 统计 (只统计 2 空格缩进的 "PASS" 行, 排除 "PASS:" 总结行)
    local p=$(echo "$output" | grep -E "^  \[.*PASS" | wc -l || true)
    local f=$(echo "$output" | grep -E "^  \[.*FAIL" | wc -l || true)
    # 兼容总结行 "[S*]  PASS: X" 格式
    if [ "$p" -eq 0 ]; then
        p=$(echo "$output" | grep -c "  PASS" || true)
    fi
    if [ "$f" -eq 0 ]; then
        f=$(echo "$output" | grep -E "FAIL: [1-9]|FAIL: [0-9]+ / [0-9]+$" | wc -l || true)
        # 如果只有总结行的 FAIL: 0, 则不算失败
        local f0=$(echo "$output" | grep -E "FAIL:[[:space:]]*0" | wc -l || true)
        if [ "$f0" -gt 0 ] && [ "$f" -eq 0 ]; then
            f=0
        fi
    fi
    p=${p:-0}
    f=${f:-0}

    # 显示测试摘要
    local summary
    summary=$(echo "$output" | grep -E "Summary" | head -1)
    echo "│ $summary"
    echo "│ PASS=$p, FAIL=$f"

    TOTAL_PASS=$((TOTAL_PASS + p))
    TOTAL_FAIL=$((TOTAL_FAIL + f))
    TOTAL_TESTS=$((TOTAL_TESTS + 1))
    echo "└──"
    echo ""
}

# 基本测试
echo "[基本功能测试]"
echo "─────────────────"
for MODULE in "${MODULES[@]}"; do
    run_test "$MODULE" \
        "testbench_${MODULE}.v" \
        "${RTL_FILES[$MODULE]}" \
        "${TOPS[$MODULE]}"
done

# 压力测试
echo "[压力 / 边角测试]"
echo "─────────────────"
for STRESS_TEST in "${STRESS[@]}"; do
    run_test "$STRESS_TEST" \
        "testbench_${STRESS_TEST}.v" \
        "${RTL_FILES[$STRESS_TEST]}" \
        "${TOPS[$STRESS_TEST]}"
done

# 汇总
echo "═══════════════════════════════════════════════════════"
echo "测试结果汇总"
echo "═══════════════════════════════════════════════════════"
echo "  模块测试数: $TOTAL_TESTS"
echo "  总 PASS:    $TOTAL_PASS"
echo "  总 FAIL:    $TOTAL_FAIL"
echo "  详细日志:   $OUT_DIR/*.log"
echo "  VCD 波形:   *.vcd"
echo "═══════════════════════════════════════════════════════"

if [ "$TOTAL_FAIL" -eq 0 ] && [ "$TOTAL_PASS" -gt 0 ]; then
    echo ""
    echo "✓ 全部测试通过!"
    exit 0
else
    echo ""
    echo "✗ 有 $TOTAL_FAIL 个失败"
    exit 1
fi
