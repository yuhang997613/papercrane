# WeaveSummer — Xilinx 实施需求规格说明

> 文档版本: v1.0  
> 更新日期: 2026-06-08  
> 目标工具: Xilinx Vivado 2023.1+  
> 适用板级: Arty A7 35T (默认) / Basys 3 / Nexys A7 100T  
> PDK 对齐: GlobalFoundries 22FDX (Vdd=0.8V, 目标 2000 MHz)

---

## 1. 设计概览

WeaveSummer 是一个 5 模块协同的异构认知硬件系统，包含：
- **three_layer_cog_router** (L1/L2/L3 决策)
- **moe_router_v2** (Top-K 专家路由)
- **noc_v2_router** (4 方向网格路由)
- **emram_v2_ctrl** (eMRAM MTJ 存储控制, 8 区域, 8 MB)
- **phase_gate_unit** (CORDIC 相位累加)

顶层模块: `weave_top` (整合 5 子模块)

---

## 2. 功能需求 (Functional Requirements)

| 编号 | 需求 | 优先级 | 验证方法 |
|------|------|--------|----------|
| FR-1 | 顶层模块 `weave_top` 须实例化 5 个子模块, 无信号悬空 | P0 | 仿真 + 综合 lint |
| FR-2 | 三层路由须根据 `task_difficulty` 和 `time_budget_ms` 决策 L1/L2/L3 | P0 | testbench_weave_top |
| FR-3 | eMRAM 8 区域独立寻址, 区域 ID 由 `addr[31:24]` 解码 | P0 | emram_v2_stress |
| FR-4 | NoC 路由器须根据 `local_x/local_y` 路由 flit 到 4 方向 | P1 | noc_v2_stress |
| FR-5 | MoE 路由器须输出 Top-2 专家 ID | P1 | moe_v2_stress |
| FR-6 | Phase Gate 须支持相位累加, 复位可清除 | P1 | phase_gate_stress |
| FR-7 | 复位 (`rst_n`, 低有效) 须异步清除所有寄存器 | P0 | 全部 stress 测试 |
| FR-8 | 任务完成须拉高 `task_done` 至少 1 周期 | P0 | integration test |

---

## 3. 性能需求 (Performance Requirements)

| 编号 | 指标 | 需求值 | 验证方法 |
|------|------|--------|----------|
| PR-1 | 主时钟频率 | ≥ 100 MHz (10 ns 周期) | 静态时序分析 (STA) |
| PR-2 | 决策延迟 (任务输入到 `task_done`) | ≤ 5 时钟周期 | 仿真时序测量 |
| PR-3 | eMRAM 读延迟 (32-bit word) | ≤ 4 时钟周期 | 仿真 + multicycle_path |
| PR-4 | 流水线吞吐率 | ≥ 1 任务/周期 | 仿真压力测试 |
| PR-5 | 复位恢复时间 | ≤ 20 ns | 仿真 + STA |

---

## 4. 资源预算 (Resource Budget)

### 4.1 逻辑资源

| 资源 | 预算 | 实测 (Yosys) | 占比 (Arty A7) |
|------|------|--------------|-----------------|
| LUT (总计) | ≤ 1,000 | 142 | <5% (20,800 可用) |
| FF (总计) | ≤ 1,000 | 389 | <1% (40,800 可用) |
| LUT6 | ≤ 500 | 117 | <1% |
| MUXF7/MUXF8 | ≤ 50 | 12+6 | <1% |
| CARRY4 | ≤ 20 | 2 | <1% |

### 4.2 存储资源

| 资源 | 预算 | 实测 | 备注 |
|------|------|------|------|
| BRAM (18Kb) | 0 | 0 | eMRAM 由 PDK MTJ 阵列提供 |
| BRAM (36Kb) | 0 | 0 | 同上 |
| eMRAM 容量 | ≥ 8 MB | 8 MB | 区域寻址 8-bit 前缀 |
| Distributed RAM | ≤ 1 KB | 0 | 无 |

### 4.3 I/O 资源

| 资源 | 预算 | 实测 | 占比 |
|------|------|------|------|
| 用户 I/O | ≤ 100 | ~50 | ~20% (Arty A7: 210 I/O) |
| 差分 I/O | 0 | 0 | 仅 LVCMOS33 |
| 高速收发器 (GT) | 0 | 0 | 不使用 |
| 时钟输入 (CC) | 1 | 1 | 100 MHz 板载 |

---

## 5. I/O 需求 (I/O Requirements)

### 5.1 I/O 标准

| 信号类型 | I/O 标准 | 电压 | 备注 |
|----------|----------|------|------|
| 全部用户 I/O | LVCMOS33 | 3.3V | Arty A7/Basys 3/Nexys A7 通用 |
| 时钟 | LVCMOS33 | 3.3V | 100 MHz 板载晶振 |
| 复位 | LVCMOS33 | 3.3V | 低有效, 内部上拉 |

### 5.2 管脚分配 (Arty A7 35T)

| 端口 | 管脚 | 类型 | 备注 |
|------|------|------|------|
| `clk` | E3 | Input | 100 MHz |
| `rst_n` | C2 | Input | BTNC |
| `task_valid` | D9 | Input | BTNL |
| `task_difficulty[0..3]` | A8, C11, C10, A10 | Input | SW[0..3] |
| `time_budget_ms[0..3]` | A9, B9, B10, B11 | Input | SW[4..7] |
| `mem_wen` | C9 | Input | BTNR |
| `mem_ren` | B8 | Input | BTND |
| `mem_wdata[0..3]` | H5, J5, T9, T10 | Input | SW/PMOD |
| `mem_rdata[0..3]` | G6, G5, F6, F5 | Output | LED[4..7] |
| `mem_region_id[0..3]` | E1, G1, G2, G3 | Output | LED[8..11] |
| `selected_layer[0..1]` | E2, F2 | Output | RGB LED |
| `layer1_active` | U1 | Output | LED[0] |
| `layer2_active` | T1 | Output | LED[1] |
| `layer3_active` | R1 | Output | LED[2] |
| `task_done` | P1 | Output | LED[3] |
| `confidence[0..5]` | D4, E5, D5, E6, A6, A5 | Output | 7-seg/LED |

### 5.3 扩展 I/O (256-bit 特征)

完整 256-bit `task_features` 通过以下接口输入：
- **PMOD JA (8-bit) + PMOD JB (8-bit)**: 16-bit 总线, 串行/并行协议
- **UART**: 115200 baud, 8N1 (调试接口)
- **SPI Flash**: XIP 模式预加载任务模板
- **BRAM 主机接口**: 32-bit 数据, 14-bit 地址 (16K 容量任务缓存)

---

## 6. 时序需求 (Timing Requirements)

### 6.1 时钟

| 时钟名 | 频率 | 周期 | 占空比 | 抖动 |
|--------|------|------|--------|------|
| `clk` | 100 MHz | 10.0 ns | 50% ± 5% | ≤ 100 ps |
| `clk_200` (内部, 可选) | 200 MHz | 5.0 ns | 50% ± 5% | ≤ 100 ps |
| `clk_uart` (内部) | 16x 波特率 | 满足 UART | 50% | - |

### 6.2 时序约束

```tcl
# 主时钟
create_clock -name clk -period 10.0 [get_ports clk]

# 时钟不确定性
set_clock_uncertainty 0.5 [get_clocks clk]

# 异步复位
set_false_path -from [get_ports rst_n]

# 输入延迟
set_input_delay  -min 2.0 -clock clk [all_inputs]
set_input_delay  -max 5.0 -clock clk [all_inputs]

# 输出延迟
set_output_delay -min 1.0 -clock clk [all_outputs]
set_output_delay -max 6.0 -clock clk [all_outputs]

# 多周期路径 (eMRAM 4 周期读)
set_multicycle_path -setup 4 -from [get_ports mem_addr] -to [get_ports mem_rdata]
set_multicycle_path -hold  3 -from [get_ports mem_addr] -to [get_ports mem_rdata]
```

### 6.3 时序例外

| 路径 | 处理 | 原因 |
|------|------|------|
| `rst_n` 异步路径 | `set_false_path` | 异步信号, 不需同步 |
| eMRAM 读路径 | 多周期 4 | 慢速 MTJ 读取 |
| NoC 跨时钟域 | `set_false_path` | 异步握手 (valid/credit) |
| 调试 ILA 信号 | `set_false_path` | 观察用, 不影响功能 |

---

## 7. 功耗/热需求 (Power/Thermal)

| 编号 | 指标 | 需求 | 备注 |
|------|------|------|------|
| PW-1 | 静态电流 | ≤ 100 mA | @ Vdd=0.8V (PDK), FPGA 端 3.3V |
| PW-2 | 动态功耗 | ≤ 500 mW | 100 MHz, 25% 切换率 |
| PW-3 | 散热 | 自然对流 | Arty A7 无散热片 |
| PW-4 | 工作温度 | 0-85°C (商业级) | 室温验证 |
| PW-5 | 电源电压 | Vddcore=1.0V, Vcco=3.3V | Xilinx 推荐 |

---

## 8. 工具需求 (Tool Requirements)

| 工具 | 版本 | 用途 |
|------|------|------|
| Xilinx Vivado | 2023.1+ (推荐 2024.1) | 综合 + 实现 + 比特流 |
| Digilent Board Files | 最新版 | 板级支持 (arty_a7 等) |
| Digilent Adept | 2.4+ | USB-JTAG 烧录 |
| Icarus Verilog | 12.0+ | 仿真验证 |
| Yosys | 0.33+ | 工艺无关资源估算 |
| GTKWave | 3.3+ | VCD 波形分析 |

---

## 9. 验证需求 (Verification Requirements)

### 9.1 仿真验证

| 测试 | 工具 | 状态 |
|------|------|------|
| 5 模块基本功能 | Icarus Verilog | ✓ 11/11 通过 |
| 5 模块压力测试 | Icarus Verilog | ✓ 全部通过 |
| 顶层集成 (weave_top) | Icarus Verilog | ✓ 6/6 通过 |
| VCD 波形生成 | Icarus `$dumpfile` | ✓ 10 个 VCD |
| FPGA 时序仿真 | Vivado xsim | 待 Vivado 验证 |

### 9.2 综合验证

| 测试 | 工具 | 状态 |
|------|------|------|
| 工艺无关综合 (Yosys) | Yosys 0.33 | ✓ 完成 |
| Xilinx 7-series 综合 (Vivado) | Vivado synth_design | 待验证 |
| 时序收敛 (STA) | Vivado report_timing | 待验证 |
| 功耗估算 | Vivado report_power | 待验证 |

### 9.3 板上验证 (待执行)

| 测试 | 方法 | 通过准则 |
|------|------|----------|
| 比特流下载 | Vivado Hardware Manager | 无 CRC 错误 |
| 时钟启动 | 示波器/ILA | 100 MHz ± 5% |
| 基本功能 | 拨动开关观察 LED | 行为与仿真一致 |
| 长时间稳定性 | 烧录后运行 1 小时 | 无挂起/异常 |
| 复位恢复 | 按 BTNC | 全部输出清零 |

---

## 10. 文件交付清单 (Deliverables)

### 10.1 RTL 源码
```
papercrane/sim/
├── weave_top.v                  顶层集成
├── three_layer_cog_router.v     决策层
├── moe_router_v2.v              专家路由
├── noc_v2_router.v              NoC 路由
├── emram_v2_ctrl.v              eMRAM 控制
├── emram_v2_ctrl_synth.v        综合版 (无大 mem)
└── phase_gate_unit.v            相位门
```

### 10.2 约束文件
```
constraints/
├── weave_top.xdc                主约束
├── weave_top.sdc                Synopsys 约束
├── emram_v2.xdc
├── moe_v2.xdc
├── noc_v2.xdc
├── phase_gate.xdc
├── three_layer.xdc
├── pins_arty_a7.xdc             板级
├── pins_basys3.xdc
└── pins_nexys_a7.xdc
```

### 10.3 工程脚本
```
vivado_create_project.tcl       工程创建
vivado_synth_impl.tcl           综合+实现
vivado_program.tcl              烧录
vivado_run_all.tcl              一键全流程
Makefile / fpga_build.bat       跨平台入口
```

### 10.4 验证交付
```
build/                          仿真输出 (VCD + log)
synth_results/                  综合日志
vivado_output/                  比特流 + 报告
FPGA_RESOURCE_REPORT.txt        资源报告
XILINX_SETUP.md                 上板指南
```

---

## 11. 风险与缓解 (Risks & Mitigation)

| 风险 | 概率 | 影响 | 缓解措施 |
|------|------|------|----------|
| Vivado 版本不兼容 | 中 | 中 | 锁定 2023.1+ 测试 |
| Digilent board file 缺失 | 中 | 高 | 文档化安装步骤 |
| 板级时序不收敛 | 低 | 中 | 综合策略用 Performance_ExtraTimingOpt |
| eMRAM 仿真模型不准确 | 中 | 中 | 综合版 `emram_v2_ctrl_synth.v` 替代 |
| I/O 数量超出预算 | 低 | 中 | 256-bit 特征用串行接口分片 |
| PDK 行为与 FPGA 行为差异 | 中 | 低 | 仿真 + 板上验证双重确认 |

---

## 12. 验收准则 (Acceptance Criteria)

### 12.1 仿真验收
- [x] 11 模块测试 100% 通过
- [x] 48/48 断言通过
- [x] 0 失败
- [x] VCD 波形完整 (含 5 模块)

### 12.2 综合验收 (待 Vivado 验证)
- [ ] LUT ≤ 1,000
- [ ] FF ≤ 1,000
- [ ] 时序 Fmax ≥ 100 MHz
- [ ] 功耗 ≤ 500 mW

### 12.3 板上验收 (待执行)
- [ ] 比特流下载成功
- [ ] 100 MHz 时钟锁定
- [ ] 基本功能正确
- [ ] 复位恢复正确
- [ ] 1 小时稳定运行

---

**变更记录:**

| 版本 | 日期 | 描述 |
|------|------|------|
| v1.0 | 2026-06-08 | 初版, 基于 Yosys 综合数据 |

**相关文档:**
- [XILINX_SETUP.md](file:///c:/Users/lenovo/WorkBuddy/Claw/brain/WeaveSummer/papercrane/sim/XILINX_SETUP.md) — 上板步骤
- [FPGA_RESOURCE_REPORT.txt](file:///c:/Users/lenovo/WorkBuddy/Claw/brain/WeaveSummer/papercrane/sim/FPGA_RESOURCE_REPORT.txt) — 资源报告
- [full_integration_phases.md](file:///c:/Users/lenovo/WorkBuddy/Claw/brain/WeaveSummer/quantum%20communication/full_integration_phases.md) — 项目集成计划
