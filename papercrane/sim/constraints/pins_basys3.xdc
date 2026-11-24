# ═══════════════════════════════════════════════════════
# WeaveSummer — Basys 3 管脚分配
# Board: Digilent Basys 3 (XC7A35T CPG236)
# ═══ 100 MHz 主时钟, 16 个开关, 16 个 LED, 5 个按钮 ═══
# ═══════════════════════════════════════════════════════

# ─── 时钟 (Basys 3 100 MHz) ───
set_property PACKAGE_PIN W5 [get_ports clk]
set_property IOSTANDARD LVCMOS33 [get_ports clk]

# ─── 复位 (BTNC, 中央按钮, 低有效) ───
set_property PACKAGE_PIN U18 [get_ports rst_n]
set_property IOSTANDARD LVCMOS33 [get_ports rst_n]

# ─── 任务输入 ───
# task_valid -> BTNL (左侧按钮)
set_property PACKAGE_PIN T17 [get_ports task_valid]
set_property IOSTANDARD LVCMOS33 [get_ports task_valid]

# task_difficulty[3:0] -> SW[3:0]
set_property PACKAGE_PIN V17 [get_ports {task_difficulty[0]}]
set_property PACKAGE_PIN V16 [get_ports {task_difficulty[1]}]
set_property PACKAGE_PIN W16 [get_ports {task_difficulty[2]}]
set_property PACKAGE_PIN W17 [get_ports {task_difficulty[3]}]
set_property IOSTANDARD LVCMOS33 [get_ports {task_difficulty[*]}]

# time_budget_ms[3:0] -> SW[7:4]
set_property PACKAGE_PIN W15 [get_ports {time_budget_ms[0]}]
set_property PACKAGE_PIN V15 [get_ports {time_budget_ms[1]}]
set_property PACKAGE_PIN W14 [get_ports {time_budget_ms[2]}]
set_property PACKAGE_PIN W13 [get_ports {time_budget_ms[3]}]
set_property IOSTANDARD LVCMOS33 [get_ports {time_budget_ms[*]}]

# mem_wen -> BTNR
set_property PACKAGE_PIN T18 [get_ports mem_wen]
set_property IOSTANDARD LVCMOS33 [get_ports mem_wen]

# mem_ren -> BTND
set_property PACKAGE_PIN U17 [get_ports mem_ren]
set_property IOSTANDARD LVCMOS33 [get_ports mem_ren]

# ─── eMRAM 数据 (低 4 位) ───
# mem_wdata[3:0] -> LED[3:0]
set_property PACKAGE_PIN U16 [get_ports {mem_wdata[0]}]
set_property PACKAGE_PIN E19 [get_ports {mem_wdata[1]}]
set_property PACKAGE_PIN U19 [get_ports {mem_wdata[2]}]
set_property PACKAGE_PIN V19 [get_ports {mem_wdata[3]}]
set_property IOSTANDARD LVCMOS33 [get_ports {mem_wdata[*]}]

# mem_rdata[3:0] -> LED[7:4]
set_property PACKAGE_PIN W18 [get_ports {mem_rdata[0]}]
set_property PACKAGE_PIN U15 [get_ports {mem_rdata[1]}]
set_property PACKAGE_PIN U14 [get_ports {mem_rdata[2]}]
set_property PACKAGE_PIN V14 [get_ports {mem_rdata[3]}]
set_property IOSTANDARD LVCMOS33 [get_ports {mem_rdata[*]}]

# mem_region_id[3:0] -> LED[11:8]
set_property PACKAGE_PIN V13 [get_ports {mem_region_id[0]}]
set_property PACKAGE_PIN V3 [get_ports {mem_region_id[1]}]
set_property PACKAGE_PIN W3 [get_ports {mem_region_id[2]}]
set_property PACKAGE_PIN U3 [get_ports {mem_region_id[3]}]
set_property IOSTANDARD LVCMOS33 [get_ports {mem_region_id[*]}]

# ─── 顶层输出 ───
# layer1_active -> LED12
set_property PACKAGE_PIN P3 [get_ports layer1_active]
set_property IOSTANDARD LVCMOS33 [get_ports layer1_active]

# layer2_active -> LED13
set_property PACKAGE_PIN N3 [get_ports layer2_active]
set_property IOSTANDARD LVCMOS33 [get_ports layer2_active]

# layer3_active -> LED14
set_property PACKAGE_PIN P1 [get_ports layer3_active]
set_property IOSTANDARD LVCMOS33 [get_ports layer3_active]

# task_done -> LED15
set_property PACKAGE_PIN L1 [get_ports task_done]
set_property IOSTANDARD LVCMOS33 [get_ports task_done]

# selected_layer[1:0] -> 7-segment anodes
set_property PACKAGE_PIN W4 [get_ports {selected_layer[0]}]
set_property PACKAGE_PIN V4 [get_ports {selected_layer[1]}]
set_property IOSTANDARD LVCMOS33 [get_ports {selected_layer[*]}]

# ─── 电压标准 ───
set_property CFGBVS VCCO [current_design]
set_property CONFIG_VOLTAGE 3.3 [current_design]
