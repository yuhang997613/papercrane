#!/bin/bash
# ═══════════════════════════════════════════════════════════════════════
# WeaveSummer 256 PCU Mesh - WSL Icarus Verilog 仿真脚本 (轨道 F1)
# ═══════════════════════════════════════════════════════════════════════
# 流程:
#   1. 检查 iverilog
#   2. 编译 4 个 PCU mesh RTL + testbench
#   3. 仿真运行, 收集 PASS/FAIL
#   4. VCD 波形生成
#   5. 总结报告
# ═══════════════════════════════════════════════════════════════════════

set -e

# Windows path → WSL path
WINDOWS_TB_DIR="$(cd "$(dirname "$0")" && pwd)"
RTL_DIR="$WINDOWS_TB_DIR/rtl/pcu_mesh"
TB_FILE="$WINDOWS_TB_DIR/testbench_pcu_mesh.v"
OUT_DIR="$WINDOWS_TB_DIR/build"

echo "═══════════════════════════════════════════════════════════════"
echo "WeaveSummer 256 PCU Mesh - WSL Verilog 仿真 (轨道 F1)"
echo "═══════════════════════════════════════════════════════════════"
echo "TB 目录:  $WINDOWS_TB_DIR"
echo "RTL 目录: $RTL_DIR"
echo "TB 文件:  $TB_FILE"
echo "输出目录: $OUT_DIR"
echo ""

# ═══ Step 1: 检查 iverilog ═══
echo "[1/5] 检查 Icarus Verilog..."
if ! command -v iverilog &> /dev/null; then
    echo "  iverilog 未安装, 正在尝试安装..."
    sudo apt-get update -qq 2>/dev/null || true
    sudo apt-get install -y iverilog 2>/dev/null || true
fi

if ! command -v iverilog &> /dev/null; then
    echo "  ✗ iverilog 不可用, 请手动安装: sudo apt-get install iverilog"
    exit 1
fi
IVERILOG_VERSION=$(iverilog -V 2>&1 | head -1)
echo "  ✓ $IVERILOG_VERSION"

if ! command -v vvp &> /dev/null; then
    echo "  ✗ vvp (仿真运行时) 不可用"
    exit 1
fi
echo "  ✓ vvp 可用"
echo ""

# ═══ Step 2: 检查 RTL 文件 ═══
echo "[2/5] 检查 RTL 文件..."
if [ ! -d "$RTL_DIR" ]; then
    echo "  ✗ RTL 目录不存在: $RTL_DIR"
    echo "  请先在 Windows 端运行:"
    echo "    python papercrane/sim/gen_pcu_mesh_rtl.py"
    exit 1
fi

RTL_FILES=()
for module in pcu_tile pcu_dispatcher pcu_collector pcu_mesh_top; do
    RTL_FILE="$RTL_DIR/${module}.v"
    if [ -f "$RTL_FILE" ]; then
        SIZE=$(stat -c%s "$RTL_FILE")
        LINES=$(wc -l < "$RTL_FILE")
        echo "  ✓ ${module}.v ($SIZE bytes, $LINES lines)"
        RTL_FILES+=("$RTL_FILE")
    else
        echo "  ✗ 缺少 RTL: ${module}.v"
        exit 1
    fi
done

if [ ! -f "$TB_FILE" ]; then
    echo "  ✗ 缺少 testbench: $TB_FILE"
    exit 1
fi
TB_SIZE=$(stat -c%s "$TB_FILE")
echo "  ✓ testbench_pcu_mesh.v ($TB_SIZE bytes)"
echo ""

# ═══ Step 3: 编译 ═══
echo "[3/5] 编译 (iverilog -g2012)..."
mkdir -p "$OUT_DIR"
COMPILE_LOG="$OUT_DIR/pcu_mesh_compile.log"

iverilog -g2012 -o "$OUT_DIR/pcu_mesh.vvp" \
    "$TB_FILE" "${RTL_FILES[@]}" 2>&1 | tee "$COMPILE_LOG" | head -20

if [ ! -f "$OUT_DIR/pcu_mesh.vvp" ]; then
    echo ""
    echo "  ✗ 编译失败, 请检查 $COMPILE_LOG"
    cat "$COMPILE_LOG"
    exit 1
fi
VVP_SIZE=$(stat -c%s "$OUT_DIR/pcu_mesh.vvp")
echo ""
echo "  ✓ 编译成功: pcu_mesh.vvp ($VVP_SIZE bytes)"
echo ""

# ═══ Step 4: 仿真运行 ═══
echo "[4/5] 仿真运行 (vvp)..."
SIM_LOG="$OUT_DIR/pcu_mesh.log"
VCD_FILE="$WINDOWS_TB_DIR/pcu_mesh.vcd"

# 先删除旧的 VCD (在 TB 目录和 OUT 目录都尝试)
[ -f "$VCD_FILE" ] && rm -f "$VCD_FILE"
[ -f "$OUT_DIR/pcu_mesh.vcd" ] && rm -f "$OUT_DIR/pcu_mesh.vcd"

# 在 TB 目录运行 vvp, 让 $dumpfile 生成的 VCD 落在 TB 目录
VVP_OUTPUT=$(cd "$WINDOWS_TB_DIR" && vvp "$OUT_DIR/pcu_mesh.vvp" 2>&1)
echo "$VVP_OUTPUT" > "$SIM_LOG"

# 提取关键信息
echo "$VVP_OUTPUT" | tail -30
echo ""

# 统计 PASS/FAIL (用 SUMMARY 行确认, 避免误计)
PASS_NUM=$(echo "$VVP_OUTPUT" | grep -E "^\s*PASS:" | head -1 | grep -oE "[0-9]+" | head -1 || echo 0)
FAIL_NUM=$(echo "$VVP_OUTPUT" | grep -E "^\s*FAIL:" | head -1 | grep -oE "[0-9]+" | head -1 || echo 0)
PASS_NUM=${PASS_NUM:-0}
FAIL_NUM=${FAIL_NUM:-0}

# 检查 VCD
VCD_GENERATED="NO"
VCD_SIZE=0
VCD_PATH=""
if [ -f "$VCD_FILE" ]; then
    VCD_GENERATED="YES"
    VCD_SIZE=$(stat -c%s "$VCD_FILE")
    VCD_PATH="$VCD_FILE"
elif [ -f "$OUT_DIR/pcu_mesh.vcd" ]; then
    # VCD 落在 OUT_DIR 时, 拷贝回 TB 目录
    cp "$OUT_DIR/pcu_mesh.vcd" "$VCD_FILE"
    VCD_GENERATED="YES"
    VCD_SIZE=$(stat -c%s "$VCD_FILE")
    VCD_PATH="$VCD_FILE"
fi

echo "  ── 仿真结果 ──"
echo "  PASS:     $PASS_NUM"
echo "  FAIL:     $FAIL_NUM"
echo "  VCD:      $VCD_GENERATED ($VCD_SIZE bytes)"
echo ""

# ═══ Step 5: 总结 ═══
echo "[5/5] 总结"
echo "═══════════════════════════════════════════════════════════════"
echo "  PCU Mesh 仿真报告"
echo "═══════════════════════════════════════════════════════════════"
echo "  编译产物: $OUT_DIR/pcu_mesh.vvp"
echo "  仿真日志: $SIM_LOG"
echo "  编译日志: $COMPILE_LOG"
if [ "$VCD_GENERATED" = "YES" ]; then
    echo "  VCD 波形: $VCD_FILE ($VCD_SIZE bytes)"
fi
echo ""
echo "  测试结果: $PASS_NUM PASS, $FAIL_NUM FAIL"
echo "═══════════════════════════════════════════════════════════════"

if [ "$FAIL_NUM" -eq 0 ] && [ "$PASS_NUM" -gt 0 ]; then
    echo ""
    echo "  ✓ 全部测试通过"
    if [ "$VCD_GENERATED" = "YES" ]; then
        echo "  ✓ VCD 波形已生成, 可用 GTKWave 打开查看"
        echo "      gtkwave $VCD_FILE"
    fi
    exit 0
else
    echo ""
    echo "  ✗ 仿真失败, 请检查 $SIM_LOG"
    exit 1
fi
