#!/usr/bin/env python3
"""
gen_pcu_mesh_rtl.py — 导出 256 PCU Mesh Verilog 到磁盘

将 wave_domain.hdl.pcu_mesh_gen 生成的 4 个模块 (pcu_tile, pcu_dispatcher,
pcu_collector, pcu_mesh_top) 写入 papercrane/sim/rtl/pcu_mesh/ 目录, 供
Icarus Verilog 编译和 WSL 仿真使用。

Usage:
    python papercrane/sim/gen_pcu_mesh_rtl.py             # 默认 16×16
    python papercrane/sim/gen_pcu_mesh_rtl.py --mesh 8 8   # 自定义尺寸
    python papercrane/sim/gen_pcu_mesh_rtl.py --variants 3 # ×N 变体
"""

import sys
import argparse
from pathlib import Path

# 添加项目根到 path
project_root = Path(__file__).parent.parent.parent
sys.path.insert(0, str(project_root))
sys.path.insert(0, str(project_root / "wave_domain"))

from wave_domain.hdl.pcu_mesh_gen import (
    generate_pcu_mesh_subsystem,
    generate_pcu_mesh_variants,
    estimate_pcu_mesh_metrics,
)


def generate_default(out_dir: Path, mesh_w: int = 16, mesh_h: int = 16) -> None:
    """生成默认 (单变体) PCU mesh RTL"""
    out_dir.mkdir(parents=True, exist_ok=True)
    sub = generate_pcu_mesh_subsystem(mesh_w=mesh_w, mesh_h=mesh_h)
    for name, code in sub.items():
        path = out_dir / f"{name}.v"
        path.write_text(code, encoding="utf-8")
        print(f"  ✓ {path.name}  ({len(code)} chars, {code.count(chr(10))} lines)")
    # 写 manifest
    manifest = out_dir / "MANIFEST.txt"
    m = estimate_pcu_mesh_metrics(mesh_w, mesh_h, "GF_22FDX")
    lines = [
        f"PCU Mesh Manifest ({mesh_w}x{mesh_h})",
        "=" * 50,
        f"Modules: {', '.join(sub.keys())}",
        f"PCU count:   {m['n_pcu']}",
        f"Total LUT:   {m['total_lut']}",
        f"Total FF:    {m['total_ff']}",
        f"Total BRAM:  {m['total_bram_kb']} KB",
        f"Total DSP:   {m['total_dsp']}",
        f"Peak power:  {m['peak_power_w']} W @ {m['freq_mhz']} MHz",
        f"PDK:         {m['pdk']}",
    ]
    manifest.write_text("\n".join(lines), encoding="utf-8")
    print(f"  ✓ {manifest.name}")


def generate_variants(out_dir: Path, n: int) -> None:
    """生成 ×N 变体 (输出到子目录)"""
    out_dir.mkdir(parents=True, exist_ok=True)
    variants = generate_pcu_mesh_variants(n)
    # 按 variant 分目录
    by_variant: dict = {}
    for k, v in variants.items():
        if k.startswith("__manifest_"):
            continue
        # 提取 variant idx: 名字 = "<module>_v<idx>_<W>x<H>"
        parts = k.split("_")
        # 找到 v<idx> 段
        for p in parts:
            if p.startswith("v") and p[1:].isdigit():
                idx = int(p[1:])
                by_variant.setdefault(idx, {})[k] = v
                break
    for idx, modules in sorted(by_variant.items()):
        sub_dir = out_dir / f"v{idx}"
        sub_dir.mkdir(parents=True, exist_ok=True)
        for name, code in modules.items():
            # 提取纯模块名 (去掉 _v0_16x16 后缀)
            base = name.split("_v")[0]
            # 文件名 = <base>_<W>x<H>.v
            # 从 name 中提取 WxH
            for p in name.split("_"):
                if "x" in p and p.split("x")[0].isdigit():
                    wxh = p
                    break
            else:
                wxh = ""
            file_name = f"{base}_{wxh}.v" if wxh else f"{base}.v"
            path = sub_dir / file_name
            path.write_text(code, encoding="utf-8")
            print(f"  ✓ v{idx}/{path.name}  ({len(code)} chars)")
    # 写总 manifest
    for k, v in variants.items():
        if k.startswith("__manifest_"):
            (out_dir / f"{k}.txt").write_text(v, encoding="utf-8")
            print(f"  ✓ {k}.txt")


def main():
    parser = argparse.ArgumentParser(description="Generate PCU Mesh Verilog RTL")
    parser.add_argument("--out", type=str, default=None,
                        help="输出目录 (默认 papercrane/sim/rtl/pcu_mesh)")
    parser.add_argument("--mesh", type=int, nargs=2, default=[16, 16],
                        metavar=("W", "H"), help="网格尺寸 (默认 16 16)")
    parser.add_argument("--variants", type=int, default=0,
                        help="生成 ×N 变体 (0=单变体, >0=多变体)")
    args = parser.parse_args()

    if args.out is None:
        args.out = str(project_root / "papercrane" / "sim" / "rtl" / "pcu_mesh")
    out_dir = Path(args.out)

    print("=" * 60)
    print("256 PCU Mesh RTL 导出")
    print("=" * 60)
    print(f"输出目录: {out_dir}")
    print()

    if args.variants > 0:
        print(f"[1/1] 生成 ×{args.variants} 变体...")
        generate_variants(out_dir, args.variants)
    else:
        w, h = args.mesh
        print(f"[1/1] 生成 {w}×{h} = {w*h} PCU mesh...")
        generate_default(out_dir, w, h)

    print()
    print("=" * 60)
    print("✓ 完成")
    print("=" * 60)


if __name__ == "__main__":
    main()
