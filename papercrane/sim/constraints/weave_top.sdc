# ═══════════════════════════════════════════════════════
# WeaveSummer 顶层集成 — Synopsys SDC 约束 (综合阶段)
# ═══════════════════════════════════════════════════════

# ─── 时钟定义 ───
create_clock -name clk -period 10.0 [get_ports clk]
# 100 MHz 时钟 (开发板 100 MHz 晶振)

set_clock_uncertainty 0.5 [get_clocks clk]
set_clock_latency 1.0 [get_clocks clk]
set_clock_transition 0.2 [get_clocks clk]

# ─── 异步复位 ───
set_false_path -from [get_ports rst_n]

# ─── 输入/输出延迟 ───
set_input_delay  -min 2.0 -clock clk [get_ports {task_valid mem_wen mem_ren mem_addr mem_wdata noc_local_x noc_local_y}]
set_input_delay  -max 5.0 -clock clk [get_ports {task_features task_difficulty time_budget_ms mem_wen mem_ren mem_addr mem_wdata noc_local_x noc_local_y}]

set_output_delay -min 1.0 -clock clk [get_ports {task_done layer1_active layer2_active layer3_active confidence moe_top_k_0 moe_top_k_1 mem_region_id selected_layer mem_rdata}]
set_output_delay -max 6.0 -clock clk [get_ports {task_done layer1_active layer2_active layer3_active confidence moe_top_k_0 moe_top_k_1 mem_region_id selected_layer mem_rdata noc_flit_out_n}]

# ─── 多周期路径 ───
set_multicycle_path -setup 4 -from [get_ports mem_addr] -to [get_ports mem_rdata]
set_multicycle_path -hold  3 -from [get_ports mem_addr] -to [get_ports mem_rdata]

# ─── 驱动/负载 ───
set_driving_cell -lib_cell BUFX4 [get_ports clk]
set_driving_cell -lib_cell BUFX4 [get_ports rst_n]
set_driving_cell -lib_cell INVX1 [get_ports {task_features task_difficulty time_budget_ms mem_addr mem_wdata}]

set_load 0.5 [get_ports {selected_layer layer1_active layer2_active layer3_active confidence mem_rdata moe_top_k_0 moe_top_k_1 mem_region_id noc_flit_out_n task_done}]

# ─── 工作条件 ───
set_operating_conditions -min "ss_0.85V_-40C" -max "ff_0.95V_125C"
set_wire_load_model -name "10x10"
