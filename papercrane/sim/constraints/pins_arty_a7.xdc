# ═══════════════════════════════════════════════════════
# WeaveSummer — Arty A7 35T 管脚分配
# Board: Digilent Arty A7 (XC7A35T ICSG324)
# ═══ 100 MHz 主时钟, 16 个 LED, 4 个按钮, 4 个开关 ═══
# ═══════════════════════════════════════════════════════

# ─── 时钟 (Arty A7 100 MHz) ───
set_property PACKAGE_PIN E3 [get_ports clk]
set_property IOSTANDARD LVCMOS33 [get_ports clk]

# ─── 复位 (CPU_RESETN 按钮, 低有效) ───
set_property PACKAGE_PIN C2 [get_ports rst_n]
set_property IOSTANDARD LVCMOS33 [get_ports rst_n]

# ─── 任务输入接口 ───
# task_features[255:0] 由 32 个开关+LED 模拟 (用 SPI 接口替代, 此处用 LED 显示)
# 实际系统: 通过 UART/SPI/BRAM 接口输入完整 256-bit 特征
# task_valid (BTN0 模拟)
set_property PACKAGE_PIN D9 [get_ports task_valid]
set_property IOSTANDARD LVCMOS33 [get_ports task_valid]

# task_difficulty[15:0] -> SW[3:0] (4-bit 难度等级, 高 4 位补 0)
set_property PACKAGE_PIN A8 [get_ports {task_difficulty[0]}]
set_property PACKAGE_PIN C11 [get_ports {task_difficulty[1]}]
set_property PACKAGE_PIN C10 [get_ports {task_difficulty[2]}]
set_property PACKAGE_PIN A10 [get_ports {task_difficulty[3]}]
set_property IOSTANDARD LVCMOS33 [get_ports {task_difficulty[*]}]

# time_budget_ms[15:0] -> SW[7:4] (4-bit 时间预算, 高 4 位补 0)
set_property PACKAGE_PIN A9 [get_ports {time_budget_ms[0]}]
set_property PACKAGE_PIN B9 [get_ports {time_budget_ms[1]}]
set_property PACKAGE_PIN B10 [get_ports {time_budget_ms[2]}]
set_property PACKAGE_PIN B11 [get_ports {time_budget_ms[3]}]
set_property IOSTANDARD LVCMOS33 [get_ports {time_budget_ms[*]}]

# ─── eMRAM 主机接口 ───
# mem_addr[31:0] -> 通过 PMOD JA/JB (16-bit I/O) 模拟, 实际使用 SPI 控制器
# mem_wen, mem_ren -> BTN1, BTN2
set_property PACKAGE_PIN C9 [get_ports mem_wen]
set_property PACKAGE_PIN B8 [get_ports mem_ren]
set_property IOSTANDARD LVCMOS33 [get_ports {mem_wen mem_ren}]

# mem_wdata[3:0] -> LED[3:0] (显示写入数据低 4 位)
set_property PACKAGE_PIN H5 [get_ports {mem_wdata[0]}]
set_property PACKAGE_PIN J5 [get_ports {mem_wdata[1]}]
set_property PACKAGE_PIN T9 [get_ports {mem_wdata[2]}]
set_property PACKAGE_PIN T10 [get_ports {mem_wdata[3]}]
set_property IOSTANDARD LVCMOS33 [get_ports {mem_wdata[*]}]

# mem_rdata[3:0] -> LED[7:4] (读回显示)
set_property PACKAGE_PIN G6 [get_ports {mem_rdata[0]}]
set_property PACKAGE_PIN G5 [get_ports {mem_rdata[1]}]
set_property PACKAGE_PIN F6 [get_ports {mem_rdata[2]}]
set_property PACKAGE_PIN F5 [get_ports {mem_rdata[3]}]
set_property IOSTANDARD LVCMOS33 [get_ports {mem_rdata[*]}]

# mem_region_id[3:0] -> LED[11:8] (区域 ID)
set_property PACKAGE_PIN E1 [get_ports {mem_region_id[0]}]
set_property PACKAGE_PIN G1 [get_ports {mem_region_id[1]}]
set_property PACKAGE_PIN G2 [get_ports {mem_region_id[2]}]
set_property PACKAGE_PIN G3 [get_ports {mem_region_id[3]}]
set_property IOSTANDARD LVCMOS33 [get_ports {mem_region_id[*]}]

# ─── NoC 网格坐标 ───
# noc_local_x[2:0] -> LED[14:12] (显示当前 X 坐标低 3 位)
set_property PACKAGE_PIN H4 [get_ports {noc_local_x[0]}]
set_property PACKAGE_PIN J4 [get_ports {noc_local_x[1]}]
set_property PACKAGE_PIN J3 [get_ports {noc_local_x[2]}]
set_property IOSTANDARD LVCMOS33 [get_ports {noc_local_x[*]}]

# noc_local_y[2:0] -> LED[15] + 单色 LED (RGB)
set_property PACKAGE_PIN H6 [get_ports {noc_local_y[0]}]
set_property IOSTANDARD LVCMOS33 [get_ports {noc_local_y[*]}]

# ─── 顶层输出 ───
# selected_layer[1:0] -> RGB LED 颜色 (R/G/B 编码层)
set_property PACKAGE_PIN E2 [get_ports {selected_layer[0]}]
set_property IOSTANDARD LVCMOS33 [get_ports {selected_layer[*]}]
# 注: Arty A7 RGB LED 是低电平有效
set_property IOSTANDARD LVCMOS33 [get_ports {selected_layer[1]}]

# layer1_active -> LED0
set_property PACKAGE_PIN U1 [get_ports layer1_active]
set_property IOSTANDARD LVCMOS33 [get_ports layer1_active]

# layer2_active -> LED1
set_property PACKAGE_PIN T1 [get_ports layer2_active]
set_property IOSTANDARD LVCMOS33 [get_ports layer2_active]

# layer3_active -> LED2
set_property PACKAGE_PIN R1 [get_ports layer3_active]
set_property IOSTANDARD LVCMOS33 [get_ports layer3_active]

# task_done -> LED3 (任务完成指示)
set_property PACKAGE_PIN P1 [get_ports task_done]
set_property IOSTANDARD LVCMOS33 [get_ports task_done]

# confidence[7:0] -> 7-segment + LED 复合显示
# 此处用 LED 高 8 位简化
set_property PACKAGE_PIN D4 [get_ports {confidence[0]}]
set_property PACKAGE_PIN E5 [get_ports {confidence[1]}]
set_property PACKAGE_PIN D5 [get_ports {confidence[2]}]
set_property PACKAGE_PIN E6 [get_ports {confidence[3]}]
set_property PACKAGE_PIN A6 [get_ports {confidence[4]}]
set_property PACKAGE_PIN A5 [get_ports {confidence[5]}]
set_property IOSTANDARD LVCMOS33 [get_ports {confidence[*]}]

# moe_top_k[3:0] -> 7-segment 显示器 (通过 seg 控制器)
# 此处仅示例
set_property PACKAGE_PIN K1 [get_ports {moe_top_k_0[0]}]
set_property PACKAGE_PIN H1 [get_ports {moe_top_k_0[1]}]
set_property IOSTANDARD LVCMOS33 [get_ports {moe_top_k_0[*] moe_top_k_1[*]}]

# ─── 电压标准 ───
set_property CFGBVS VCCO [current_design]
set_property CONFIG_VOLTAGE 3.3 [current_design]
