# ═══════════════════════════════════════════════════════
# WeaveSummer — Nexys A7 100T 管脚分配
# Board: Digilent Nexys A7 (XC7A100T CSG324)
# ═══ 100 MHz 主时钟, 16 个开关, 16 个 LED, 5 个按钮 ═══
# ═══════════════════════════════════════════════════════

# ─── 时钟 (Nexys A7 100 MHz) ───
set_property PACKAGE_PIN E3 [get_ports clk]
set_property IOSTANDARD LVCMOS33 [get_ports clk]

# ─── 复位 (BTNC) ───
set_property PACKAGE_PIN C2 [get_ports rst_n]
set_property IOSTANDARD LVCMOS33 [get_ports rst_n]

# ─── 任务输入 ───
# task_valid -> BTNL
set_property PACKAGE_PIN D9 [get_ports task_valid]
set_property IOSTANDARD LVCMOS33 [get_ports task_valid]

# task_difficulty[3:0] -> SW[3:0]
set_property PACKAGE_PIN A8 [get_ports {task_difficulty[0]}]
set_property PACKAGE_PIN C11 [get_ports {task_difficulty[1]}]
set_property PACKAGE_PIN C10 [get_ports {task_difficulty[2]}]
set_property PACKAGE_PIN A10 [get_ports {task_difficulty[3]}]
set_property IOSTANDARD LVCMOS33 [get_ports {task_difficulty[*]}]

# time_budget_ms[3:0] -> SW[7:4]
set_property PACKAGE_PIN A9 [get_ports {time_budget_ms[0]}]
set_property PACKAGE_PIN B9 [get_ports {time_budget_ms[1]}]
set_property PACKAGE_PIN B10 [get_ports {time_budget_ms[2]}]
set_property PACKAGE_PIN B11 [get_ports {time_budget_ms[3]}]
set_property IOSTANDARD LVCMOS33 [get_ports {time_budget_ms[*]}]

# mem_wen, mem_ren
set_property PACKAGE_PIN C9 [get_ports mem_wen]
set_property PACKAGE_PIN B8 [get_ports mem_ren]
set_property IOSTANDARD LVCMOS33 [get_ports {mem_wen mem_ren}]

# mem_wdata[3:0] -> LED[3:0]
set_property PACKAGE_PIN H5 [get_ports {mem_wdata[0]}]
set_property PACKAGE_PIN J5 [get_ports {mem_wdata[1]}]
set_property PACKAGE_PIN T9 [get_ports {mem_wdata[2]}]
set_property PACKAGE_PIN T10 [get_ports {mem_wdata[3]}]
set_property IOSTANDARD LVCMOS33 [get_ports {mem_wdata[*]}]

# mem_rdata[3:0] -> LED[7:4]
set_property PACKAGE_PIN G6 [get_ports {mem_rdata[0]}]
set_property PACKAGE_PIN G5 [get_ports {mem_rdata[1]}]
set_property PACKAGE_PIN F6 [get_ports {mem_rdata[2]}]
set_property PACKAGE_PIN F5 [get_ports {mem_rdata[3]}]
set_property IOSTANDARD LVCMOS33 [get_ports {mem_rdata[*]}]

# mem_region_id[3:0] -> LED[11:8]
set_property PACKAGE_PIN E1 [get_ports {mem_region_id[0]}]
set_property PACKAGE_PIN G1 [get_ports {mem_region_id[1]}]
set_property PACKAGE_PIN G2 [get_ports {mem_region_id[2]}]
set_property PACKAGE_PIN G3 [get_ports {mem_region_id[3]}]
set_property IOSTANDARD LVCMOS33 [get_ports {mem_region_id[*]}]

# layer1_active -> LED12
set_property PACKAGE_PIN J1 [get_ports layer1_active]
set_property IOSTANDARD LVCMOS33 [get_ports layer1_active]

# layer2_active -> LED13
set_property PACKAGE_PIN H2 [get_ports layer2_active]
set_property IOSTANDARD LVCMOS33 [get_ports layer2_active]

# layer3_active -> LED14
set_property PACKAGE_PIN J2 [get_ports layer3_active]
set_property IOSTANDARD LVCMOS33 [get_ports layer3_active]

# task_done -> LED15
set_property PACKAGE_PIN H3 [get_ports task_done]
set_property IOSTANDARD LVCMOS33 [get_ports task_done]

# ─── 电压标准 ───
set_property CFGBVS VCCO [current_design]
set_property CONFIG_VOLTAGE 3.3 [current_design]
