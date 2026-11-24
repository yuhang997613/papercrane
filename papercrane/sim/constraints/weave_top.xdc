# ═══════════════════════════════════════════════════════
# WeaveSummer 顶层集成 — Xilinx XDC 约束
# 目标: Artix-7 XC7A35T / XC7A100T
# PDK: GlobalFoundries 22FDX (Vdd=0.8V, 目标 2000 MHz)
# ═══════════════════════════════════════════════════════

# ─── 时钟约束 ───
# 主时钟 100 MHz (开发板 100 MHz 晶振)
create_clock -name clk -period 10.0 [get_ports clk]

# 时钟不确定性 (考虑时钟抖动)
set_clock_uncertainty 0.5 [get_clocks clk]

# ─── 异步复位 ───
# 复位信号为异步, 标记 false path
set_false_path -from [get_ports rst_n]

# ─── 输入延迟 ───
# 输入相对于时钟的延迟约束
set_input_delay -clock clk -min 2.0 [get_ports {
    task_valid
    mem_wen
    mem_ren
    mem_addr
    mem_wdata
    noc_local_x
    noc_local_y
}]

set_input_delay -clock clk -max 5.0 [get_ports {
    task_features
    task_difficulty
    time_budget_ms
    mem_wen
    mem_ren
    mem_addr
    mem_wdata
    noc_local_x
    noc_local_y
}]

# ─── 输出延迟 ───
set_output_delay -clock clk -min 1.0 [get_ports {
    task_done
    layer1_active
    layer2_active
    layer3_active
    confidence
    moe_top_k_0
    moe_top_k_1
    mem_region_id
    selected_layer
    mem_rdata
}]

set_output_delay -clock clk -max 6.0 [get_ports {
    task_done
    layer1_active
    layer2_active
    layer3_active
    confidence
    moe_top_k_0
    moe_top_k_1
    mem_region_id
    selected_layer
    mem_rdata
    noc_flit_out_n
}]

# ─── 多周期路径 (内部) ───
# eMRAM 大型 mem 操作允许 4 周期
set_multicycle_path -setup 4 -from [get_ports mem_addr] -to [get_ports mem_rdata]
set_multicycle_path -hold  3 -from [get_ports mem_addr] -to [get_ports mem_rdata]

# ─── 区域约束 (Pblock) ───
# Three-Layer + MoE: 核心区
#create_pblock core_logic
#add_cells_to_pblock [get_pblocks core_logic] [get_cells -hierarchical -filter {PRIMITIVE_TYPE =~ "LUT.*"}]
#resize_pblock [get_pblocks core_logic] -from {0 0} -to {40 40}

# ─── 比特流配置 ───
set_property CONFIG_VOLTAGE 1.0 [current_design]
set_property CFGBVS VCCO [current_design]
set_property BITSTREAM.GENERAL.PERFFILE "Performance" [current_design]
set_property BITSTREAM.CONFIG.CONFIGRATE 50 [current_design]

# ─── 物理约束 ───
# 管脚分配 (默认, 由 Vivado 自动决定)
#set_property PACKAGE_PIN "E3" [get_ports clk]
#set_property PACKAGE_PIN "C2" [get_ports rst_n]
#set_property IOSTANDARD LVCMOS33 [get_ports clk]
#set_property IOSTANDARD LVCMOS33 [get_ports rst_n]
