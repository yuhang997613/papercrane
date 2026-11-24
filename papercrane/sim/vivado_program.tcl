# ═══════════════════════════════════════════════════════
# WeaveSummer — Vivado 烧录脚本
# 用法: vivado -mode batch -source vivado_program.tcl -tclargs <bitfile>
# ═══════════════════════════════════════════════════════

if {$argc < 1} {
    puts "Usage: vivado_program.tcl <bit_file>"
    exit 1
}

set BIT_FILE [lindex $argv 0]
if {![file exists $BIT_FILE]} {
    puts "ERROR: Bit file not found: $BIT_FILE"
    exit 1
}

puts "Programming $BIT_FILE ..."

# 打开硬件管理器
open_hw_manager
connect_hw_server -url localhost:3121

# 自动检测板子
set TARGETS [get_hw_targets]
if {[llength $TARGETS] == 0} {
    puts "ERROR: No hardware target found"
    puts "  Check USB connection and Digilent Adept drivers"
    exit 1
}

current_hw_target [lindex $TARGETS 0]
set DEVICES [get_hw_devices]
if {[llength $DEVICES] == 0} {
    puts "ERROR: No device found"
    exit 1
}

set DEVICE [lindex $DEVICES 0]
current_hw_device $DEVICE

# 烧录
set_property PROGRAM.FILE $BIT_FILE $DEVICE
program_hw_devices $DEVICE

puts "  ✓ Bitstream programmed to $DEVICE"
puts "  Press CPU_RESETN to reset the design"
