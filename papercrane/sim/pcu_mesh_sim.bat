@echo off
REM ═══════════════════════════════════════════════════════════════════════
REM  WeaveSummer 256 PCU Mesh - WSL 仿真 (Windows 一键入口)
REM  轨道 F1
REM  用法:
REM    pcu_mesh_sim.bat
REM
REM  流程:
REM    1. 重新生成 RTL (python gen_pcu_mesh_rtl.py)
REM    2. 调用 WSL 运行 run_pcu_mesh_wsl.sh
REM    3. 显示 VCD 路径
REM ═══════════════════════════════════════════════════════════════════════

setlocal

set "SCRIPT_DIR=%~dp0"
set "WSL_TB_DIR=/mnt/c/Users/lenovo/WorkBuddy/Claw/brain/WeaveSummer/papercrane/sim"

echo ════════════════════════════════════════════════════════════════
echo   WeaveSummer 256 PCU Mesh - WSL 仿真 (轨道 F1)
echo ════════════════════════════════════════════════════════════════
echo.

REM Step 1: 重新生成 RTL
echo [1/3] 重新生成 PCU Mesh RTL...
cd /d "%SCRIPT_DIR%"
python "%SCRIPT_DIR%gen_pcu_mesh_rtl.py"
if errorlevel 1 (
    echo   [X] RTL 生成失败
    exit /b 1
)
echo.

REM Step 2: 复制到 WSL 路径并运行
echo [2/3] 调用 WSL 运行仿真...
wsl bash -c "cd %WSL_TB_DIR% && bash run_pcu_mesh_wsl.sh"
set WSL_EXIT=%ERRORLEVEL%
echo.

REM Step 3: 报告 VCD
echo [3/3] 仿真完成, 退出码: %WSL_EXIT%
if exist "%SCRIPT_DIR%pcu_mesh.vcd" (
    echo   VCD 波形: %SCRIPT_DIR%pcu_mesh.vcd
    for %%A in ("%SCRIPT_DIR%pcu_mesh.vcd") do echo   VCD 大小: %%~zA bytes
) else (
    echo   [警告] VCD 文件未生成
)
echo.

if %WSL_EXIT% == 0 (
    echo ════════════════════════════════════════════════════════════════
    echo   仿真成功
    echo ════════════════════════════════════════════════════════════════
) else (
    echo ════════════════════════════════════════════════════════════════
    echo   仿真失败
    echo ════════════════════════════════════════════════════════════════
)

exit /b %WSL_EXIT%
