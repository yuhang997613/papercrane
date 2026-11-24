# ═══════════════════════════════════════════════════════
# WeaveSummer — 一键全流程 (创建 + 综合 + 实现 + 烧录)
# 用法: vivado -mode batch -source vivado_run_all.tcl -tclargs [arty_a7|basys3|nexys_a7]
# ═══════════════════════════════════════════════════════

# 解析命令行参数
set BOARD "arty_a7"
if {$argc >= 1} {
    set BOARD [lindex $argv 0]
}

puts "════════════════════════════════════════════════════════"
puts "  WeaveSummer Full Build Flow"
puts "  Board: $BOARD"
puts "════════════════════════════════════════════════════════"

# ─── 步骤 1: 创建项目 ───
puts ""
puts "[1/4] Creating Vivado project..."
source "[file normalize .]/vivado_create_project.tcl"

# ─── 步骤 2: 综合 + 实现 + 比特流 ───
puts ""
puts "[2/4] Running synthesis + implementation..."
source "[file normalize .]/vivado_synth_impl.tcl"

# ─── 步骤 3: 烧录到板子 (如果连接) ───
puts ""
puts "[3/4] Programming board..."
set PROJ_DIR "[file normalize .]/vivado_proj"
set BIT_FILE [glob -nocomplain "$PROJ_DIR/${TOP_MODULE}_*.bit"]
if {[llength $BIT_FILE] > 0} {
    set BIT [lindex $BIT_FILE 0]
    if {[catch {
        open_hw_manager
        connect_hw_server -url localhost:3121
        current_hw_target [get_hw_targets */xilinx_tcf/Digilent/*]
        set_property PROGRAM.FILE $BIT [get_hw_devices xc7a35t_0]
        program_hw_devices [get_hw_devices xc7a35t_0]
        puts "  ✓ Bitstream programmed to board"
    } err]} {
        puts "  WARNING: Program step failed: $err"
        puts "  (This is OK if board is not connected)"
    }
} else {
    puts "  WARNING: Bitstream not found"
}

# ─── 步骤 4: 报告 ───
puts ""
puts "[4/4] Final report..."
set OUT_DIR "[file normalize .]/vivado_output"

if {[file exists "$OUT_DIR/impl_utilization.rpt"]} {
    puts ""
    puts "  ┌── Resource Utilization ──┐"
    set fh [open "$OUT_DIR/impl_utilization.rpt" r]
    set lines [split [read $fh] "\n"]
    close $fh
    set printed 0
    foreach line $lines {
        if {[regexp {^\s*(LUT|FF|BRAM|IO|DSP)\s} $line]} {
            puts "  │ $line"
            incr printed
            if {$printed > 10} { break }
        }
    }
    puts "  └──────────────────────────┘"
}

puts ""
puts "════════════════════════════════════════════════════════"
puts "  ✓ WeaveSummer Build Complete"
puts "  Bitstream: $OUT_DIR/${TOP_MODULE}.bit"
puts "════════════════════════════════════════════════════════"
