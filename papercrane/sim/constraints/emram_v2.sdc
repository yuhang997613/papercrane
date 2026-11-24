# ═══════════════════════════════════════════════════════
# WeaveSummer 量子子系统 - SDC 通用约束文件
# (适用于 Intel/Altera Quartus, Synopsys DC, Yosys 等)
# ═══════════════════════════════════════════════════════

# 主时钟 100 MHz
create_clock -name clk -period 10.0 [get_ports clk]

# 时钟不确定性
set_clock_uncertainty 0.5 [all_clocks]

# 异步复位
set_false_path -from [get_ports rst_n]
set_false_path -to [get_ports rst_n]

# 输入延迟
set_input_delay -clock clk -min 2.0 [all_inputs]
set_input_delay -clock clk -max 4.0 [all_inputs]

# 输出延迟
set_output_delay -clock clk -min 2.0 [all_outputs]
set_output_delay -clock clk -max 4.0 [all_outputs]

# 最大扇出
set_max_fanout 32 [all_inputs]
