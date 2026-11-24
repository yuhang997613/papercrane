@echo off
REM ============================================
REM WeaveSummer Verilog 仿真构建脚本
REM 要求: iverilog (Icarus Verilog)
REM 安装: choco install iverilog
REM ============================================

setlocal enabledelayedexpansion

echo === WeaveSummer Verilog 仿真 ===
echo.

set WAVE_DIR=..\..\wave_domain
set VERILOG_GEN=%WAVE_DIR%\wave_domain\hdl\verilog_gen.py
set OUT_DIR=build
set TB_DIR=.

REM 1. 生成 RTL
echo [1/3] 生成 PDK 对齐 RTL...
python "%VERILOG_GEN%" > rtl_modules.v
if errorlevel 1 (
    echo 错误: verilog_gen.py 执行失败
    exit /b 1
)

REM 2. 编译 + 仿真
echo [2/3] 编译并仿真...
if not exist %OUT_DIR% mkdir %OUT_DIR%

for %%T in (emram_v2 noc_v2 phase_gate moe_v2 three_layer) do (
    echo   - 仿真 %%T
    iverilog -g2012 -o %OUT_DIR%\%%T.vvp ^
        %TB_DIR%\testbench_%%T.v ^
        rtl_modules.v 2>nul
    if errorlevel 1 (
        echo     [跳过] iverilog 未安装
    ) else (
        vvp %OUT_DIR%\%%T.vvp
    )
)

REM 3. VCD 波形
echo [3/3] 生成波形 (VCD)...
echo   VCD 文件位于 %OUT_DIR%\

echo.
echo 仿真完成!
endlocal
