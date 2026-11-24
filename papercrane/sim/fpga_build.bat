@echo off
REM ═══════════════════════════════════════════════════════
REM  WeaveSummer — Windows 一键构建脚本
REM  用法:
REM    fpga_build.bat sim
REM    fpga_build.bat synth
REM    fpga_build.bat vivado arty_a7
REM    fpga_build.bat program
REM    fpga_build.bat clean
REM ═══════════════════════════════════════════════════════

setlocal

set TOP=weave_top
set BOARD=arty_a7
if not "%2"=="" set BOARD=%2

if "%1"=="sim" goto :sim
if "%1"=="synth" goto :synth
if "%1"=="vivado" goto :vivado
if "%1"=="program" goto :program
if "%1"=="clean" goto :clean
goto :help

:sim
echo [Running iverilog regression tests...]
wsl bash -c "cd /mnt/c/Users/lenovo/WorkBuddy/Claw/brain/WeaveSummer/papercrane/sim && bash run_regression.sh"
goto :end

:synth
echo [Running Yosys synthesis...]
wsl bash -c "cd /mnt/c/Users/lenovo/WorkBuddy/Claw/brain/WeaveSummer/papercrane/sim && yosys -p 'read_verilog -sv %TOP%.v three_layer_cog_router.v moe_router_v2.v phase_gate_unit.v noc_v2_router.v emram_v2_ctrl_synth.v; hierarchy -check -top %TOP%; proc; opt; fsm; opt; synth_xilinx -top %TOP%; stat -tech xilinx' > synth_results/%TOP%_xilinx.log 2>&1"
echo [Done. Log: synth_results\%TOP%_xilinx.log]
goto :end

:vivado
echo [Running Vivado flow for %BOARD%...]
vivado -mode batch -source vivado_run_all.tcl -tclargs %BOARD% -notrace
goto :end

:program
if not exist "vivado_output\%TOP%.bit" (
    echo [ERROR: vivado_output\%TOP%.bit not found, run fpga_build.bat vivado first]
    exit /b 1
)
vivado -mode batch -source vivado_program.tcl -tclargs vivado_output\%TOP%.bit -notrace
goto :end

:clean
echo [Cleaning build outputs...]
if exist vivado_proj rmdir /s /q vivado_proj
if exist vivado_output rmdir /s /q vivado_output
if exist build\*.vvp del /q build\*.vvp
if exist build\*.log del /q build\*.log
if exist *.vcd del /q *.vcd
echo [Cleaned]
goto :end

:help
echo ═══════════════════════════════════════════════════════
echo   WeaveSummer FPGA Build (Windows)
echo ═══════════════════════════════════════════════════════
echo.
echo Usage: fpga_build.bat ^<command^> [board]
echo.
echo Commands:
echo   sim                  Run Icarus regression tests
echo   synth                Run Yosys resource estimation
echo   vivado [board]       Vivado synth+impl+bitstream
echo   program              Program board with .bit
echo   clean                Clean build outputs
echo.
echo Boards: arty_a7 (default) ^| basys3 ^| nexys_a7
echo.
echo Examples:
echo   fpga_build.bat sim
echo   fpga_build.bat vivado basys3
echo   fpga_build.bat program

:end
endlocal
