#!/bin/bash
# ═══════════════════════════════════════════════════════
# WeaveSummer 量子子系统 - WSL/Linux Verilog 仿真脚本
# 在 WSL Ubuntu 中运行真 RTL 仿真
# ═══════════════════════════════════════════════════════

set -e

WAVE_DIR="../../wave_domain"
VERILOG_GEN="$WAVE_DIR/wave_domain/hdl/verilog_gen.py"
RTL_FILE="rtl_modules.v"
TB_DIR="."
OUT_DIR="build"

echo "═══════════════════════════════════════════════════════"
echo "WeaveSummer 量子子系统 - WSL Verilog 仿真"
echo "═══════════════════════════════════════════════════════"
echo ""

# ═══ Step 1: 检查 iverilog ═══
echo "[1/4] 检查 iverilog 安装..."
if ! command -v iverilog &> /dev/null; then
    echo "  iverilog 未安装, 尝试安装..."
    sudo apt-get update -qq
    sudo apt-get install -y iverilog gtkwave
    if ! command -v iverilog &> /dev/null; then
        echo "  [失败] 无法安装 iverilog"
        exit 1
    fi
fi
IVERILOG_VERSION=$(iverilog -V 2>&1 | head -1)
echo "  ✓ $IVERILOG_VERSION"
echo ""

# ═══ Step 2: 生成 RTL ═══
echo "[2/4] 生成 PDK 对齐 RTL..."
python3 "$VERILOG_GEN" > "$RTL_FILE" 2>&1 || true
# 提取所有 module 块
echo "  ✓ RTL 生成完成"
RTL_SIZE=$(wc -l < "$RTL_FILE")
echo "  ✓ 共 $RTL_SIZE 行 RTL"
echo ""

# ═══ Step 3: 编译 + 仿真 ═══
echo "[3/4] 编译并仿真 5 个模块..."
mkdir -p "$OUT_DIR"

PASS_COUNT=0
TOTAL_COUNT=5
declare -A RESULTS

for MODULE in emram_v2 noc_v2 phase_gate moe_v2 three_layer; do
    echo ""
    echo "  ┌─ 仿真: $MODULE ─"
    TB_FILE="testbench_${MODULE}.v"

    # 编译
    if [ ! -f "$TB_FILE" ]; then
        echo "  │ [跳过] testbench 文件不存在: $TB_FILE"
        RESULTS[$MODULE]="SKIP"
        continue
    fi

    iverilog -g2012 -o "$OUT_DIR/${MODULE}.vvp" \
        "$TB_FILE" "$RTL_FILE" 2>&1 | head -20

    if [ ! -f "$OUT_DIR/${MODULE}.vvp" ]; then
        echo "  │ [失败] 编译错误"
        RESULTS[$MODULE]="FAIL"
        continue
    fi

    # 仿真
    echo "  │ --- 仿真输出 ---"
    vvp "$OUT_DIR/${MODULE}.vvp" 2>&1 | tee "$OUT_DIR/${MODULE}.log" | \
        grep -E "(Test|PASS|FAIL|Summary|Error)" | head -20
    echo "  │ --- 输出结束 ---"

    # 统计
    PASS_LINE=$(grep -c "PASS" "$OUT_DIR/${MODULE}.log" 2>/dev/null || echo 0)
    FAIL_LINE=$(grep -c "FAIL" "$OUT_DIR/${MODULE}.log" 2>/dev/null || echo 0)
    echo "  │ PASS: $PASS_LINE, FAIL: $FAIL_LINE"

    if [ "$FAIL_LINE" -eq 0 ] && [ "$PASS_LINE" -gt 0 ]; then
        RESULTS[$MODULE]="PASS"
        PASS_COUNT=$((PASS_COUNT + 1))
    else
        RESULTS[$MODULE]="FAIL"
    fi
done

# ═══ Step 4: 总结 ═══
echo ""
echo "═══════════════════════════════════════════════════════"
echo "仿真结果汇总"
echo "═══════════════════════════════════════════════════════"
for MODULE in emram_v2 noc_v2 phase_gate moe_v2 three_layer; do
    echo "  $MODULE: ${RESULTS[$MODULE]}"
done
echo ""
echo "总计: $PASS_COUNT / $TOTAL_COUNT 通过"
echo "═══════════════════════════════════════════════════════"

if [ "$PASS_COUNT" -eq "$TOTAL_COUNT" ]; then
    echo "✓ 全部仿真通过!"
    exit 0
else
    echo "✗ 部分仿真失败"
    exit 1
fi
