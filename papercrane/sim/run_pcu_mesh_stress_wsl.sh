#!/bin/bash
# ═══════════════════════════════════════════════════════════════════════
# WeaveSummer F2: 256 PCU Mesh 压力测试 WSL 仿真脚本
# ═══════════════════════════════════════════════════════════════════════

set -e

WINDOWS_TB_DIR="$(cd "$(dirname "$0")" && pwd)"
RTL_DIR="$WINDOWS_TB_DIR/rtl/pcu_mesh"
TB_FILE="$WINDOWS_TB_DIR/testbench_pcu_mesh_stress.v"
OUT_DIR="$WINDOWS_TB_DIR/build"

echo "═══════════════════════════════════════════════════════════════"
echo "WeaveSummer F2: 256 PCU Mesh 压力测试 - WSL 仿真"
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
    echo "  X iverilog 不可用"
    exit 1
fi
IVERILOG_VERSION=$(iverilog -V 2>&1 | head -1)
echo "  OK $IVERILOG_VERSION"
echo ""

# ═══ Step 2: 检查 RTL 文件 ═══
echo "[2/5] 检查 RTL 文件..."
if [ ! -d "$RTL_DIR" ]; then
    echo "  X RTL 目录不存在: $RTL_DIR"
    echo "  请先在 Windows 端运行 gen_pcu_mesh_rtl.py"
    exit 1
fi
RTL_FILES=()
for module in pcu_tile pcu_dispatcher pcu_collector pcu_mesh_top; do
    RTL_FILE="$RTL_DIR/${module}.v"
    if [ -f "$RTL_FILE" ]; then
        SIZE=$(stat -c%s "$RTL_FILE")
        LINES=$(wc -l < "$RTL_FILE")
        echo "  OK ${module}.v ($SIZE bytes, $LINES lines)"
        RTL_FILES+=("$RTL_FILE")
    else
        echo "  X 缺少 RTL: ${module}.v"
        exit 1
    fi
done
echo ""

# ═══ Step 3: 编译 ═══
echo "[3/5] 编译 (iverilog -g2012)..."
mkdir -p "$OUT_DIR"
COMPILE_LOG="$OUT_DIR/pcu_mesh_stress_compile.log"

iverilog -g2012 -o "$OUT_DIR/pcu_mesh_stress.vvp" \
    "$TB_FILE" "${RTL_FILES[@]}" 2>&1 | tee "$COMPILE_LOG" | head -20

if [ ! -f "$OUT_DIR/pcu_mesh_stress.vvp" ]; then
    echo ""
    echo "  X 编译失败, 请检查 $COMPILE_LOG"
    cat "$COMPILE_LOG"
    exit 1
fi
VVP_SIZE=$(stat -c%s "$OUT_DIR/pcu_mesh_stress.vvp")
echo ""
echo "  OK 编译成功: pcu_mesh_stress.vvp ($VVP_SIZE bytes)"
echo ""

# ═══ Step 4: 仿真运行 ═══
echo "[4/5] 仿真运行 (vvp)..."
SIM_LOG="$OUT_DIR/pcu_mesh_stress.log"
VCD_FILE="$WINDOWS_TB_DIR/pcu_mesh_stress.vcd"

# 先删除旧的 VCD
[ -f "$VCD_FILE" ] && rm -f "$VCD_FILE"
[ -f "$OUT_DIR/pcu_mesh_stress.vcd" ] && rm -f "$OUT_DIR/pcu_mesh_stress.vcd"

# 在 TB 目录运行 vvp, 让 VCD 落在 TB 目录
VVP_OUTPUT=$(cd "$WINDOWS_TB_DIR" && vvp "$OUT_DIR/pcu_mesh_stress.vvp" 2>&1)
echo "$VVP_OUTPUT" > "$SIM_LOG"

# 提取关键信息
echo "$VVP_OUTPUT" | tail -40
echo ""

# 统计 PASS/FAIL
PASS_NUM=$(echo "$VVP_OUTPUT" | grep -E "^\s*PASS:" | head -1 | grep -oE "[0-9]+" | head -1 || echo 0)
FAIL_NUM=$(echo "$VVP_OUTPUT" | grep -E "^\s*FAIL:" | head -1 | grep -oE "[0-9]+" | head -1 || echo 0)
# S* 标记的子测试: S0(复位) + S1~S10 = 11 项
S_PASS=$(echo "$VVP_OUTPUT" | grep -cE "^\s*\[S[0-9]+.*PASS" || true)
S_PASS=${S_PASS:-0}
S_TOTAL=11
S_FAIL=$((S_TOTAL - S_PASS))
if [ "$S_FAIL" -lt 0 ]; then S_FAIL=0; fi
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
elif [ -f "$OUT_DIR/pcu_mesh_stress.vcd" ]; then
    cp "$OUT_DIR/pcu_mesh_stress.vcd" "$VCD_FILE"
    VCD_GENERATED="YES"
    VCD_SIZE=$(stat -c%s "$VCD_FILE")
    VCD_PATH="$VCD_FILE"
fi

echo "  ── 仿真结果 ──"
echo "  [S*]  PASS: $S_PASS / 11"
echo "  [S*]  FAIL: $S_FAIL / 11"
echo "  VCD:        $VCD_GENERATED ($VCD_SIZE bytes)"
echo ""

# ═══ Step 5: 总结 ═══
echo "[5/5] 总结"
echo "═══════════════════════════════════════════════════════════════"
echo "  F2 压力测试报告"
echo "═══════════════════════════════════════════════════════════════"
echo "  编译产物: $OUT_DIR/pcu_mesh_stress.vvp"
echo "  仿真日志: $SIM_LOG"
echo "  编译日志: $COMPILE_LOG"
if [ "$VCD_GENERATED" = "YES" ]; then
    echo "  VCD 波形: $VCD_PATH ($VCD_SIZE bytes)"
fi
echo ""
echo "  [S*] 压力测试: $S_PASS / 11 通过"
echo "═══════════════════════════════════════════════════════════════"

if [ "$S_FAIL" -eq 0 ] && [ "$S_PASS" -gt 0 ]; then
    echo ""
    echo "  OK 全部压力测试通过"
    if [ "$VCD_GENERATED" = "YES" ]; then
        echo "  OK VCD 波形已生成, 可用 GTKWave 打开"
        echo "      gtkwave $VCD_FILE"
    fi
    exit 0
else
    echo ""
    echo "  X 仿真失败, 请检查 $SIM_LOG"
    exit 1
fi
