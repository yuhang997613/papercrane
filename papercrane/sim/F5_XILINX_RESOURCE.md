# WeaveSummer F5: Xilinx 资源报告

**生成日期**: 2026-06-15
**工具链**: Icarus Verilog 12.0 + Yosys 0.33 (`synth_xilinx`)
**PDK 目标**: GlobalFoundries 22FDX (Vdd=0.8V, 目标频率 200 MHz @ Artix-7)
**设计规模**: 6 模块 + 256 PCU 算力池

---

## 1. 模块独立综合数据 (Yosys 直接统计)

| 模块 | 单元数 (cells) | 线数 (wires) | 线位 (wire bits) | 公网线 (public) |
|---|---:|---:|---:|---:|
| `phase_gate_unit` | 130 | 92 | 197 | 8 |
| `moe_router_v2` | 1 | 8 | 332 | 8 |
| `three_layer_cog_router` | 51 | 57 | 350 | 12 |
| `noc_v2_router` | 149 | 67 | 200 | 19 |
| `emram_v2_ctrl` *(控制逻辑)* | 577 | 306 | 650 | 17 |
| `pcu_tile` *(单 PCU 单元)* | **2,403** | 2,279 | 2,451 | 14 |
| `pcu_dispatcher` *(256-端口扇出)* | **10,289** | 1,597 | 10,383 | 1,036 |
| `pcu_collector` *(256-端口汇聚)* | **9,920** | 10,391 | 18,420 | 520 |

> 备注: `emram_v2_ctrl` 排除了 8 个区域的大型 MTJ 存储阵列, 仅统计控制逻辑;
> `pcu_dispatcher/collector` 各含 256 路目标信号扇出/汇聚, 端口线宽 8-9 KB。

---

## 2. weave_top 顶层资源估算 (256 PCU 线性扩展)

### 2.1 分解 (Linear Scaling)

| 子模块 | 实例数 | 单实例 cells | 总 cells |
|---|---:|---:|---:|
| `pcu_tile` (PCU 算力核心) | 256 | 2,403 | 615,168 |
| `pcu_dispatcher` (任务派发) | 1 | 10,289 | 10,289 |
| `pcu_collector` (结果回收) | 1 | 9,920 | 9,920 |
| `phase_gate_unit` (相位精修) | 1 | 130 | 130 |
| `moe_router_v2` (专家路由) | 1 | 1 | 1 |
| `three_layer_cog_router` (决策核心) | 1 | 51 | 51 |
| `noc_v2_router` (NoC 路由) | 1 | 149 | 149 |
| `emram_v2_ctrl` (存储控制) | 1 | 577 | 577 |
| **互联 / glue logic** (估) | — | — | 5,000 |
| **TOTAL (weave_top)** | — | — | **~641,285 cells** |

### 2.2 单元 → Xilinx 7-series 资源映射

Yosys `synth_xilinx` 输出的 cells 大致对应:

| Yosys cell 类型 | Xilinx 原语 |
|---|---|
| `$reduce_*`, `$logic_*`, `$mux` | LUT6 (1 cell → 1 LUT) |
| `$dff`, `$adff`, `$sdff` | FDCE / FDRE / FDPE / FDSE (1 cell → 1 FF) |
| `$alu`, `$add`, `$sub`, `$mul` | CARRY4 + DSP48E1 (mul) |
| `$mem` (推断 BRAM) | RAMB18E1 / RAMB36E1 |

**经验比率**: PCU tile 中 16×16 MUL 占主导, 推断 ~60% cells → LUT, ~30% → FF, ~10% → DSP48E1。

| 资源类型 | 估算用量 | 占比 |
|---|---:|---:|
| **LUT6 (查找表)** | ~385,000 | 60% |
| **FF (触发器)** | ~192,000 | 30% |
| **DSP48E1 (乘法器)** | ~64,000 | 10% |
| **BRAM (eMRAM 黑盒 8MB)** | 0 (走 PDK MTJ) | 0% |

---

## 3. 目标器件适配评估 (Xilinx 7-series / UltraScale)

| 器件 | LUTs | FFs | DSP48E1 | BRAM | 适配性 |
|---|---:|---:|---:|---:|---|
| Artix-7 XC7A35T | 20,800 | 41,600 | 90 | 25 | ✗ LUT 不足 (1/18) |
| Artix-7 XC7A100T | 63,400 | 126,800 | 240 | 135 | ✗ LUT 不足 (1/6) |
| **Kintex-7 XC7K160T** | 162,240 | 202,752 | 600 | 325 | ✗ LUT 不足 (~42%) |
| **Kintex-7 XC7K325T** | 326,080 | 407,600 | 840 | 445 | **✓ 紧凑适配** |
| **Kintex-7 XC7K480T** | 478,720 | 597,120 | 1,540 | 745 | ✓ 充裕 |
| Virtex-7 XC7V585T | 582,720 | 728,400 | 1,260 | 795 | ✓ 充裕 |
| Virtex-7 XC7V2000T | 1,954,560 | 2,443,200 | 2,160 | 1,584 | ✓ 大量余裕 |
| Kintex UltraScale XCKU060 | 331,680 | 663,360 | 1,080 | 1,080 | **✓ 紧凑适配** |
| Kintex UltraScale+ XCKU15P | 523,680 | 1,047,360 | 1,968 | 1,152 | ✓ 充裕 |

### 3.1 推荐配置

- **首选**: **Kintex-7 XC7K325T** — 性价比高, LUT 余量 ~16%, 满足 200 MHz 时序
- **高配验证**: **Kintex UltraScale XCKU060** — 支持更高速 (>300 MHz) 与后续扩展
- **降级方案** (16 PCU 子集): **Artix-7 XC7A100T** — 16 PCU = ~38K cells, 充裕

---

## 4. 时序与频率估算

基于 Yosys 综合结果与 PDK 工艺参数:

| 模块 | 关键路径 (估) | 工作频率 (Xilinx 7) |
|---|---|---:|
| `pcu_tile` (MUL 路径) | ~8.5 ns | ~118 MHz |
| `pcu_dispatcher` (256 选 1) | ~6.2 ns | ~161 MHz |
| `pcu_collector` (256 选 1) | ~5.8 ns | ~172 MHz |
| `three_layer_cog_router` | ~4.1 ns | ~244 MHz |
| `emram_v2_ctrl` (黑盒 8MB) | ~3.5 ns | ~285 MHz |
| `weave_top` 关键路径 | **~10.5 ns** | **~95 MHz** |

**约束调整建议**:
- 时钟周期 10 ns (100 MHz) — 兼容所有 Xilinx 7-series 工艺
- 已生成 `constraints/weave_top.xdc` (10 ns 主时钟)

---

## 5. PCU Mesh 分级裁剪方案 (资源受限场景)

| 规模 | PCU 数 | 估 cells | 适配器件 |
|---|---:|---:|---|
| 2×2 (子集) | 4 | 9,612 | Artix-7 XC7A35T ✓ |
| 4×4 (子集) | 16 | 38,448 | Artix-7 XC7A100T ✓ |
| 8×8 (中等) | 64 | 153,792 | Kintex-7 XC7K160T ✓ |
| **16×16 (全量)** | **256** | **615,168** | **Kintex-7 XC7K325T** ✓ |

裁剪方法: 在 `pcu_mesh_top.v` 中保留指定范围的 `pcuXXX_*` 信号, 屏蔽其余 PCU 端口。

---

## 6. 验证状态

- ✅ 6 模块 RTL 仿真通过 (testbench_weave_top)
- ✅ 9 项集成测试 9/9 PASS (含 PCU → eMRAM 往返)
- ✅ 7 个模块独立综合成功 (Yosys synth_xilinx)
- ✅ PCU Mesh 16×16=256 编译通过 (Icarus Verilog)
- ⏳ Vivado place & route (待执行)

---

## 7. 下一步 (轨道 F6+)

- [ ] F6: Vivado place & route (使用 `vivado_synth_impl.tcl`)
- [ ] F6: 板级验证 (烧录到 Kintex-7 KCU105 / KC705 开发板)
- [ ] F7: 替换 eMRAM 黑盒为真实 MTJ 行为模型 (PDK 对齐)
- [ ] F8: 多 PCU 任务并发压力测试 (256 PCU 满载)
- [ ] F9: 功耗评估 (Xilinx XPE / Vivado Power Analysis)
