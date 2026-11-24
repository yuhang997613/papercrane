"""
生成 5 个量子子系统 RTL 文件 (供 WSL 仿真使用)

直接调用 verilog_gen.py 中的 generator 类, 输出到 .v 文件
"""

import sys
from pathlib import Path

project_root = Path(__file__).parent.parent.parent
sys.path.insert(0, str(project_root))
sys.path.insert(0, str(project_root / 'wave_domain'))

# 导入 verilog_gen.py 中的所有生成器类
from wave_domain.hdl.verilog_gen import (
    GenerateEMramV2Ctrl,
    GenerateNoCv2Router,
    GeneratePhaseGate,
    GenerateMoERouterV2,
    GenerateThreeLayerCognitiveRouter,
    generate_pdk_aware_subsystem,
)

OUT_DIR = Path(__file__).parent


def main():
    print("=== 生成 RTL 文件 ===")

    # 方式 1: PDK 对齐生成 (推荐)
    subsys = generate_pdk_aware_subsystem("GF_22FDX")

    for name, code in subsys.items():
        if name.startswith("__"):
            # 元数据, 不保存为 .v
            if name == "__drc_report__":
                (OUT_DIR / "drc_report.txt").write_text(code, encoding="utf-8")
                print(f"  ✓ {name} -> drc_report.txt")
            continue
        out_path = OUT_DIR / f"{name}.v"
        out_path.write_text(code, encoding="utf-8")
        size_kb = out_path.stat().st_size / 1024
        print(f"  ✓ {name}.v ({size_kb:.1f} KB)")

    print()
    print(f"共生成 {len([f for f in OUT_DIR.glob('*.v')])} 个 Verilog 文件")
    print(f"输出目录: {OUT_DIR}")


if __name__ == "__main__":
    main()
