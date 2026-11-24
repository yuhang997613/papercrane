# ═══════════════════════════════════════════════════════
# WeaveSummer — Vivado 综合 + 实现脚本
# 用法: vivado -mode batch -source vivado_synth_impl.tcl
# 依赖: 项目已由 vivado_create_project.tcl 创建
# ═══════════════════════════════════════════════════════

set PROJ_NAME "weave_summer"
set PROJ_DIR "[file normalize .]/vivado_proj"
set TOP_MODULE "weave_top"
set OUT_DIR "[file normalize .]/vivado_output"

# ─── 打开已存在项目 ───
if {![file exists "$PROJ_DIR/$PROJ_NAME.xpr"]} {
    puts "ERROR: Project not found at $PROJ_DIR"
    puts "  Run vivado_create_project.tcl first"
    exit 1
}
open_project "$PROJ_DIR/$PROJ_NAME.xpr"

# ─── 清理旧输出 ───
file delete -force "$OUT_DIR"
file mkdir "$OUT_DIR"

# ═══ 综合 ═══
puts "═══════════════════════════════════════════════════════"
puts "  Step 1/3: Synthesis"
puts "═══════════════════════════════════════════════════════"

reset_run synth_1
launch_runs synth_1 -to_step write_verilog -jobs 4
wait_on_run synth_1

if {[get_property PROGRESS [get_runs synth_1]] != "100%"} {
    puts "ERROR: Synthesis failed"
    exit 1
}

# 综合报告
open_run synth_1 -name synth_1
report_utilization -file "$OUT_DIR/synth_utilization.rpt"
report_timing_summary -file "$OUT_DIR/synth_timing.rpt" -delay_type min_max

# 写综合后 Verilog 网表
write_verilog -force -mode funcsim "$OUT_DIR/${TOP_MODULE}_synth.v"
write_verilog -force -mode timesim "$OUT_DIR/${TOP_MODULE}_synth_timing.v"

puts "  ✓ Synthesis done"
puts "  Reports: $OUT_DIR/synth_*.rpt"

# ═══ 实现 (Place & Route) ═══
puts ""
puts "═══════════════════════════════════════════════════════"
puts "  Step 2/3: Implementation (Place & Route)"
puts "═══════════════════════════════════════════════════════"

reset_run impl_1
launch_runs impl_1 -to_step write_bitstream -jobs 4
wait_on_run impl_1

if {[get_property PROGRESS [get_runs impl_1]] != "100%"} {
    puts "ERROR: Implementation failed"
    exit 1
}

# 实现报告
open_run impl_1 -name impl_1
report_utilization -file "$OUT_DIR/impl_utilization.rpt" -hierarchical
report_timing_summary -file "$OUT_DIR/impl_timing.rpt" -delay_type min_max
report_clock_utilization -file "$OUT_DIR/impl_clocks.rpt"
report_power -file "$OUT_DIR/impl_power.rpt"

# 写实现后网表
write_verilog -force -mode funcsim "$OUT_DIR/${TOP_MODULE}_impl.v"
write_verilog -force -mode timesim "$OUT_DIR/${TOP_MODULE}_impl_timing.v"

# 写 SDF 延迟信息
write_sdf -force "$OUT_DIR/${TOP_MODULE}_impl.sdf"

# 写 XDC 物理约束 (供后续编辑)
write_xdc -force "$OUT_DIR/${TOP_MODULE}_impl.xdc"

puts "  ✓ Implementation done"
puts "  Reports: $OUT_DIR/impl_*.rpt"

# ═══ 比特流生成 ═══
puts ""
puts "═══════════════════════════════════════════════════════"
puts "  Step 3/3: Bitstream Generation"
puts "═══════════════════════════════════════════════════════"

# 比特流已在 launch_runs impl_1 -to_step write_bitstream 中生成
# 复制到输出目录
set BITSTREAM_FILES [glob -nocomplain "$PROJ_DIR/${PROJ_NAME}.runs/impl_1/${TOP_MODULE}_*.bit"]
foreach f $BITSTREAM_FILES {
    file copy -force $f "$OUT_DIR/[file tail $f]"
    puts "  Bitstream: $OUT_DIR/[file tail $f]"
}

# 写调试探针 (可选)
write_debug_probes -force "$OUT_DIR/${TOP_MODULE}_debug.ltx"

# 写 ILA 核 (可选, 需在 RTL 中标记 mark_debug)
# write_ila_files -force "$OUT_DIR/ila_cores"

# 关闭项目
close_project

# ═══ 总结 ═══
puts ""
puts "═══════════════════════════════════════════════════════"
puts "  WeaveSummer Build Summary"
puts "═══════════════════════════════════════════════════════"

# 解析资源报告
if {[file exists "$OUT_DIR/impl_utilization.rpt"]} {
    set fh [open "$OUT_DIR/impl_utilization.rpt" r]
    set content [read $fh]
    close $fh
    puts "Resource utilization (post-PnR):"
    foreach line [split $content "\n"] {
        if {[regexp {^\s*(LUT|FF|BRAM|IO|DSP|BUFG|MMCM)\s} $line]} {
            puts "  $line"
        }
    }
}

puts ""
puts "  Output files: $OUT_DIR/"
puts "  Bitstream:    $OUT_DIR/${TOP_MODULE}.bit"
puts ""
puts "  To program board:"
puts "    vivado -mode batch -source vivado_program.tcl \\"
puts "             -tclargs $OUT_DIR/${TOP_MODULE}.bit"
puts ""
puts "═══════════════════════════════════════════════════════"
