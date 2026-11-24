# ═══════════════════════════════════════════════════════
# WeaveSummer 量子子系统 - Xilinx XDC 约束文件
# 目标: Xilinx 7-series / Ultrascale+ FPGA
# 时钟: 100 MHz (可向上扩展)
# ═══════════════════════════════════════════════════════

# 时钟约束
create_clock -name clk -period 10.0 [get_ports clk]
# 等价于 100 MHz 时钟, 周期 10 ns

# 时钟不确定性
set_clock_uncertainty 0.5 [get_clocks clk]

# 异步复位路径
set_false_path -from [get_ports rst_n]

# 端口到引脚 (示例, 实际需要根据具体板卡调整)
# 默认 100 MHz 时钟
# eMRAM v2 端口
# set_property PACKAGE_PIN E3 [get_ports clk]
# set_property IOSTANDARD LVCMOS33 [get_ports clk]
# ... 实际引脚分配

# 跨时钟域 (若有)
# set_false_path -from [get_clocks clk1] -to [get_clocks clk2]

# 输入延迟 (相对时钟)
set_input_delay -clock clk -min 2.0 [all_inputs]
set_input_delay -clock clk -max 4.0 [all_inputs]

# 输出延迟
set_output_delay -clock clk -min 2.0 [all_outputs]
set_output_delay -clock clk -max 4.0 [all_outputs]

# 电平标准
set_property IOSTANDARD LVCMOS33 [all_ports]
