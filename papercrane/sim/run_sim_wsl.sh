#!/bin/bash
# ═══════════════════════════════════════════════════════
# WeaveSummer 量子子系统 - WSL/Linux Verilog 仿真脚本
# 使用实际生成的 RTL 文件进行真仿真
# ═══════════════════════════════════════════════════════

set -e

TB_DIR="."
RTL_DIR="$TB_DIR"  # RTL 与 TB 同目录
OUT_DIR="build"

echo "═══════════════════════════════════════════════════════"
echo "WeaveSummer 量子子系统 - WSL Verilog 仿真"
echo "═══════════════════════════════════════════════════════"
echo ""

# ═══ Step 1: 检查 iverilog ═══
echo "[1/4] 检查 iverilog..."
if ! command -v iverilog &> /dev/null; then
    echo "  iverilog 未安装, 正在安装..."
    sudo apt-get update -qq
    sudo apt-get install -y iverilog
fi
IVERILOG_VERSION=$(iverilog -V 2>&1 | head -1)
echo "  ✓ $IVERILOG_VERSION"

# 检查 RTL 文件
RTL_COUNT=$(ls -1 "$RTL_DIR"/*.v 2>/dev/null | wc -l)
echo "  ✓ 发现 $RTL_COUNT 个 RTL 文件"
echo ""

# ═══ Step 2: 编译 + 仿真 ═══
echo "[2/4] 编译并仿真..."
mkdir -p "$OUT_DIR"

PASS_COUNT=0
TOTAL_COUNT=5
declare -A RESULTS
declare -A PASS_NUMS
declare -A FAIL_NUMS

# 列出可用的 RTL 文件
RTL_FILES=()
for f in "$RTL_DIR"/*.v; do
    [ -f "$f" ] && RTL_FILES+=("$f")
done

echo "  RTL 文件: ${RTL_FILES[@]##*/}"
echo ""

for MODULE in emram_v2 noc_v2 phase_gate moe_v2 three_layer; do
    TB_FILE="testbench_${MODULE}.v"
    echo "  ┌─ 仿真: $MODULE"

    if [ ! -f "$TB_FILE" ]; then
        echo "  │ [跳过] testbench 不存在"
        RESULTS[$MODULE]="SKIP"
        continue
    fi

    # 找匹配的 RTL 文件
    case $MODULE in
        emram_v2)        RTL_NAME="emram_v2_ctrl.v" ;;
        noc_v2)          RTL_NAME="noc_v2_router.v" ;;
        phase_gate)      RTL_NAME="phase_gate_unit.v" ;;
        moe_v2)          RTL_NAME="moe_router_v2.v" ;;
        three_layer)     RTL_NAME="three_layer_cog_router.v" ;;
    esac
    RTL_FILE="$RTL_DIR/$RTL_NAME"

    if [ ! -f "$RTL_FILE" ]; then
        echo "  │ [失败] RTL 不存在: $RTL_NAME"
        RESULTS[$MODULE]="FAIL"
        continue
    fi

    echo "  │ 编译: $RTL_NAME + $TB_FILE"
    iverilog -g2012 -o "$OUT_DIR/${MODULE}.vvp" \
        "$TB_FILE" "$RTL_FILE" 2>&1 | tee "$OUT_DIR/${MODULE}_compile.log" | head -10

    if [ ! -f "$OUT_DIR/${MODULE}.vvp" ]; then
        echo "  │ [失败] 编译错误"
        RESULTS[$MODULE]="FAIL"
        continue
    fi

    # 仿真
    echo "  │ --- 仿真输出 ---"
    VVP_OUTPUT=$(vvp "$OUT_DIR/${MODULE}.vvp" 2>&1)
    echo "$VVP_OUTPUT" > "$OUT_DIR/${MODULE}.log"
    echo "$VVP_OUTPUT" | head -25
    echo "  │ --- 输出结束 ---"

    # 统计 (只统计 "PASS" 单词, 不算 "Pass: 3" 等汇总行)
    PASS_NUM=$(echo "$VVP_OUTPUT" | grep -c "  PASS" || true)
    FAIL_NUM=$(echo "$VVP_OUTPUT" | grep -c "  FAIL" || true)
    PASS_NUM=${PASS_NUM:-0}
    FAIL_NUM=${FAIL_NUM:-0}
    echo "  │ PASS=$PASS_NUM, FAIL=$FAIL_NUM"
    PASS_NUMS[$MODULE]=$PASS_NUM
    FAIL_NUMS[$MODULE]=$FAIL_NUM

    if [ "$FAIL_NUM" -eq 0 ] && [ "$PASS_NUM" -gt 0 ]; then
        RESULTS[$MODULE]="PASS"
        PASS_COUNT=$((PASS_COUNT + 1))
    else
        RESULTS[$MODULE]="FAIL"
    fi
    echo ""
done

# ═══ Step 3: VCD 波形生成 ═══
echo "[3/4] VCD 波形生成..."
echo "  重新运行 eMRAM v2 生成 VCD..."
if [ -f "testbench_emram_v2.v" ] && [ -f "emram_v2_ctrl.v" ]; then
    # 修改 testbench 添加 $dumpfile
    cat > /tmp/tb_emram_vcd.v << 'EOF'
`timescale 1ns/1ps
EOF
    cat testbench_emram_v2.v >> /tmp/tb_emram_vcd.v
    sed -i 's/initial begin$/initial begin\n    $dumpfile("emram_v2.vcd");\n    $dumpvars(0, tb_emram_v2_ctrl);/' /tmp/tb_emram_vcd.v
    iverilog -g2012 -o /tmp/emram_vcd.vvp /tmp/tb_emram_vcd.v emram_v2_ctrl.v 2>&1 | head -3
    vvp /tmp/emram_vcd.vvp 2>&1 | tail -5
    if [ -f "emram_v2.vcd" ]; then
        VCD_SIZE=$(ls -la emram_v2.vcd | awk '{print $5}')
        echo "  ✓ emram_v2.vcd ($VCD_SIZE bytes)"
    fi
fi
echo ""

# ═══ Step 4: 总结 ═══
echo "[4/4] 仿真结果汇总"
echo "═══════════════════════════════════════════════════════"
TOTAL_PASS=0
TOTAL_FAIL=0
for MODULE in emram_v2 noc_v2 phase_gate moe_v2 three_layer; do
    P=${PASS_NUMS[$MODULE]:-0}
    F=${FAIL_NUMS[$MODULE]:-0}
    STATUS=${RESULTS[$MODULE]:-SKIP}
    echo "  $MODULE: $STATUS (P=$P, F=$F)"
    TOTAL_PASS=$((TOTAL_PASS + P))
    TOTAL_FAIL=$((TOTAL_FAIL + F))
done
echo ""
echo "  总计: $TOTAL_PASS PASS, $TOTAL_FAIL FAIL"
echo "  模块: $PASS_COUNT / $TOTAL_COUNT 通过"
echo "═══════════════════════════════════════════════════════"

if [ "$PASS_COUNT" -eq "$TOTAL_COUNT" ]; then
    echo ""
    echo "✓ WSL 仿真完成! 全部 5 个模块通过"
    echo "  详细日志: $OUT_DIR/*.log"
    exit 0
else
    echo ""
    echo "✗ 部分模块仿真失败, 请检查 $OUT_DIR/*.log"
    exit 1
fi
