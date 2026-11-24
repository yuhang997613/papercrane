# WeaveSummer Xilinx Vivado 配置

> 完整 Vivado 工程配置 — 一键综合 / 实现 / 烧录到目标板

## 支持的开发板

| 板级 | 器件 | BRAM | 推荐 |
|------|------|------|------|
| Arty A7 35T | XC7A35T ICSG324 | 50 | ✓ |
| Basys 3 | XC7A35T CPG236 | 50 | ✓ |
| Nexys A7 100T | XC7A100T CSG324 | 135 | ✓ (更大) |

## 文件结构

```
sim/
├── vivado_create_project.tcl    # 创建 Vivado 工程
├── vivado_synth_impl.tcl        # 综合 + 实现 + 比特流
├── vivado_program.tcl           # 烧录到板子
├── vivado_run_all.tcl           # 一键全流程
├── Makefile                     # Linux/macOS 入口
├── fpga_build.bat               # Windows 入口
├── constraints/
│   ├── weave_top.xdc            # 综合/时序约束
│   ├── weave_top.sdc            # Synopsys SDC
│   ├── pins_arty_a7.xdc         # Arty A7 管脚
│   ├── pins_basys3.xdc          # Basys 3 管脚
│   └── pins_nexys_a7.xdc        # Nexys A7 管脚
```

## 快速上手

### 1. 仿真 (无需 Vivado)

```bash
# Linux / WSL
make sim

# Windows
fpga_build.bat sim
```

### 2. Yosys 综合 (WSL)

```bash
make synth
```

### 3. Vivado 全流程

```bash
# Arty A7 (默认)
make vivado
# 或
vivado -mode batch -source vivado_run_all.tcl -tclargs arty_a7

# Basys 3
make vivado BOARD=basys3

# Nexys A7
make vivado BOARD=nexys_a7
```

### 4. 烧录到板子

```bash
make program
# 或
vivado -mode batch -source vivado_program.tcl -tclargs vivado_output/weave_top.bit
```

## 预期输出

| 文件 | 说明 |
|------|------|
| `vivado_proj/` | Vivado 工程目录 |
| `vivado_output/synth_utilization.rpt` | 综合资源报告 |
| `vivado_output/impl_utilization.rpt` | 实现资源报告 (P&R 后) |
| `vivado_output/impl_timing.rpt` | 时序分析报告 |
| `vivado_output/impl_power.rpt` | 功耗估算 |
| `vivado_output/weave_top.bit` | 比特流文件 |
| `vivado_output/weave_top_impl.sdf` | SDF 延迟信息 |
| `vivado_output/weave_top_impl.v` | 实现后网表 |

## 综合资源预期 (Arty A7)

| 资源 | 使用 | 占比 | 备注 |
|------|------|------|------|
| LUT | ~150 | <1% | 142 LUTs 估算 |
| FF | 389 | <1% | 触发器 |
| BRAM | 0 | 0% | eMRAM 在 PDK 中 |
| IO | ~50 | ~20% | 开关/LED/按钮 |

## 板级 I/O 映射 (Arty A7)

| 顶层信号 | 板级接口 |
|---------|---------|
| `clk` | E3 (100 MHz) |
| `rst_n` | C2 (BTNC, 低有效) |
| `task_valid` | D9 (BTNL) |
| `task_difficulty[3:0]` | SW[3:0] |
| `time_budget_ms[3:0]` | SW[7:4] |
| `mem_wen/ren` | BTNR, BTND |
| `mem_wdata[3:0]` | LED[3:0] |
| `mem_rdata[3:0]` | LED[7:4] |
| `mem_region_id[3:0]` | LED[11:8] |
| `selected_layer[1:0]` | RGB LED 颜色 |
| `layer1/2/3_active` | LED[0:2] |
| `task_done` | LED[3] |

## 测试方案

1. **功能测试**: 仿真通过后, 板上验证
2. **任务流程**: 拨动 SW[3:0] 设置难度, SW[7:4] 设置时间
3. **观察结果**: 
   - LED[0:2] 显示当前激活层 (L1/L2/L3)
   - LED[3] 任务完成指示
   - LED[11:8] eMRAM 区域 ID
   - LED[7:4] 读回数据

## 注意事项

1. **Vivado 版本**: 推荐 2023.1+
2. **板级文件**: 需要安装 Digilent board files
   - 下载: https://github.com/Digilent/vivado-boards/releases
3. **Digilent Adept 驱动**: 烧录前需安装 (https://digilent.com/shop/software/digilent-adept/)
4. **大规模仿真**: eMRAM 完整 mem 版本 (~80 MB) 综合时间较长
   - 推荐使用 `emram_v2_ctrl_synth.v` 替代综合
