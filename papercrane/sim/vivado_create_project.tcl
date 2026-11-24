# ═══════════════════════════════════════════════════════
# WeaveSummer — Vivado 项目创建脚本
# 用法: vivado -mode batch -source vivado_create_project.tcl
# 目标: Xilinx Artix-7 (Arty A7 / Basys 3 / Nexys A7)
# ═══════════════════════════════════════════════════════

# ─── 参数设置 ───
# 目标开发板 (arty_a7 | basys3 | nexys_a7)
set BOARD "arty_a7"
# 项目名
set PROJ_NAME "weave_summer"
# 项目目录 (相对此脚本所在位置)
set PROJ_DIR "[file normalize .]/vivado_proj"
# RTL 源目录
set RTL_DIR "[file normalize .]"
# 顶层模块名
set TOP_MODULE "weave_top"

# ─── 板级器件映射 ───
switch -- $BOARD {
  "arty_a7" {
    set PART "xc7a35ticsg324-1L"
    set BOARD_PART "digilentinc.com:arty_a7:1.1"
  }
  "basys3" {
    set PART "xc7a35tcpg236-1"
    set BOARD_PART "digilentinc.com:basys3:1.1"
  }
  "nexys_a7" {
    set PART "xc7a100tcsg324-1"
    set BOARD_PART "digilentinc.com:nexys_a7:1.2"
  }
  default {
    puts "ERROR: Unknown board '$BOARD'"
    puts "  Use: arty_a7 | basys3 | nexys_a7"
    exit 1
  }
}

puts "════════════════════════════════════════════════════════"
puts "  WeaveSummer Vivado Project Setup"
puts "  Board:     $BOARD"
puts "  Part:      $PART"
puts "  BoardPart: $BOARD_PART"
puts "  Project:   $PROJ_DIR/$PROJ_NAME"
puts "════════════════════════════════════════════════════════"

# ─── 创建项目 ───
# 删除已存在项目
if {[file exists "$PROJ_DIR"]} {
    puts "Removing existing project at $PROJ_DIR"
    file delete -force "$PROJ_DIR"
}

create_project $PROJ_NAME $PROJ_DIR -part $PART

# 启用板级支持 (如果安装了板级文件)
if {[catch {set_property board_part $BOARD_PART [current_project]} err]} {
    puts "WARNING: Board part '$BOARD_PART' not found, using part only"
    puts "         (Install Digilent board files: https://github.com/Digilent/vivado-boards)"
}

# ─── 项目配置 ───
# 仿真器
set_property target_language Verilog [current_project]
set_property simulator_language Mixed [current_project]
set_property default_lib xil_defaultlib [current_project]

# 综合策略 (默认: Flow_PerfOptimized_high)
set_property strategy Flow_PerfOptimized_high [get_runs synth_1]

# 实现策略
set_property strategy Performance_ExtraTimingOpt [get_runs impl_1]

# 仿真器 (Icarus / Vivado Simulator)
set_property -name {simulator.simulator_executable} -value {/usr/bin/iverilog} -objects [get_filesets sim_1]

# ─── 添加 RTL 源文件 ───
set RTL_FILES [list \
    "weave_top.v" \
    "three_layer_cog_router.v" \
    "moe_router_v2.v" \
    "noc_v2_router.v" \
    "emram_v2_ctrl.v" \
    "phase_gate_unit.v" \
]

foreach f $RTL_FILES {
    if {[file exists "$RTL_DIR/$f"]} {
        add_files -norecurse "$RTL_DIR/$f"
        puts "  + Added RTL: $f"
    } else {
        puts "  WARNING: $f not found"
    }
}

# 设置顶层模块
set_property top $TOP_MODULE [current_fileset]

# ─── 添加约束文件 ───
set CONSTRAINTS [list \
    "constraints/weave_top.xdc" \
    "constraints/pins_${BOARD}.xdc" \
]
foreach c $CONSTRAINTS {
    if {[file exists "$RTL_DIR/$c"]} {
        add_files -fileset constrs_1 -norecurse "$RTL_DIR/$c"
        puts "  + Added XDC: $c"
    }
}

# ─── 添加仿真文件 (可选) ───
# 创建 testbench 文件集
if {[file exists "$RTL_DIR/testbench_weave_top.v"]} {
    add_files -fileset sim_1 -norecurse "$RTL_DIR/testbench_weave_top.v"
    puts "  + Added testbench: testbench_weave_top.v"
}

# ─── 配置比特流设置 ───
set_property BITSTREAM.GENERAL.PERFFILE "Performance" [current_design]
set_property BITSTREAM.GENERAL.COMPRESS true [current_design]
set_property BITSTREAM.CONFIG.CONFIGRATE 50 [current_design]
set_property BITSTREAM.CONFIG.SPI_BUSWIDTH 4 [current_design]
set_property BITSTREAM.CONFIG.UNUSEDPIN "Pullnone" [current_design]

# ─── 报告配置 ───
set_property STEPS.SYNTH_DESIGN.ARGS.DIRECTIVE "AreaOptimized_high" [get_runs synth_1]
set_property STEPS.SYNTH_DESIGN.ARGS.RETIMING true [get_runs synth_1]
set_property STEPS.OPT_DESIGN.ARGS.DIRECTIVE "Explore" [get_runs impl_1]
set_property STEPS.PLACE_DESIGN.ARGS.DIRECTIVE "ExtraTimingOpt" [get_runs impl_1]
set_property STEPS.ROUTE_DESIGN.ARGS.DIRECTIVE "Explore" [get_runs impl_1]
set_property STEPS.POST_ROUTE_PHYS_OPT_DESIGN.ARGS.DIRECTIVE "AggressiveExplore" [get_runs impl_1]

# ─── 保存项目 ───
puts ""
puts "Saving project to $PROJ_DIR/$PROJ_NAME.xpr"
close_project

# 重新打开并保存
open_project "$PROJ_DIR/$PROJ_NAME.xpr"
save_project

puts ""
puts "════════════════════════════════════════════════════════"
puts "  ✓ Project created successfully"
puts "  Next steps:"
puts "    1. Run synthesis:   vivado -mode batch -source vivado_synth_impl.tcl"
puts "    2. Generate bistream: vivado -mode batch -source vivado_run_all.tcl"
puts "════════════════════════════════════════════════════════"
