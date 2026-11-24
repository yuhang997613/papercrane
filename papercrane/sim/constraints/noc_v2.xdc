# ═══════════════════════════════════════════════════════
# WeaveSummer NoC v2 - Xilinx XDC 约束
# 高频 (200 MHz), 24-bit 量子 flit
# ═══════════════════════════════════════════════════════

# 主时钟 200 MHz
create_clock -name clk -period 5.0 [get_ports clk]
set_clock_uncertainty 0.3 [get_clocks clk]

# 复位
set_false_path -from [get_ports rst_n]

# 高速输出 (5 ns 建立时间裕度较小)
set_input_delay  -clock clk -min 1.0 [all_inputs]
set_input_delay  -clock clk -max 2.5 [all_inputs]
set_output_delay -clock clk -min 1.0 [all_outputs]
set_output_delay -clock clk -max 2.5 [all_outputs]

# 量子 flit 高速端口使用 LVDS
# set_property IOSTANDARD LVDS_25 [get_ports flit_in[*]]
# set_property IOSTANDARD LVDS_25 [get_ports {flit_out_n[*] flit_out_e[*] flit_out_s[*] flit_out_w[*]}]

# 普通端口
set_property IOSTANDARD LVCMOS33 [all_ports]
