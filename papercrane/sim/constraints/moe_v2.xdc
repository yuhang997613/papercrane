# ═══════════════════════════════════════════════════════
# WeaveSummer MoE v2 - Xilinx XDC 约束
# 256-bit 输入, 8 专家 Top-K
# ═══════════════════════════════════════════════════════

create_clock -name clk -period 10.0 [get_ports clk]
set_clock_uncertainty 0.5 [get_clocks clk]
set_false_path -from [get_ports rst_n]

set_input_delay  -clock clk -min 2.0 [all_inputs]
set_input_delay  -clock clk -max 4.0 [all_inputs]
set_output_delay -clock clk -min 2.0 [all_outputs]
set_output_delay -clock clk -max 4.0 [all_outputs]

# 256-bit 宽输入使用 SRL (移位寄存器 LUT) 优化
# set_property SRL_STYLE "srl_reg" [get_cells -hier */features_reg*]

set_property IOSTANDARD LVCMOS33 [all_ports]
