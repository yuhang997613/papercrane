#!/usr/bin/env python3
"""F1 VCD 波形验证脚本 (修复版 - 正确处理 $dumpvars 段)"""

from pathlib import Path
import re

vcd_path = Path("pcu_mesh.vcd")
print("=" * 60)
print("F1: VCD 波形验证 (修复版)")
print("=" * 60)
print(f"File: {vcd_path}")
print(f"Size: {vcd_path.stat().st_size} bytes")
print()

content = vcd_path.read_text(encoding="utf-8", errors="ignore")
lines = content.split("\n")

# ─── 解析 VCD 头, 构建信号映射 ───
sig_id_to_name = {}
sig_id_to_width = {}
sig_id_to_type = {}
for l in lines:
    s = l.strip()
    if s.startswith("$var"):
        parts = s.split()
        if len(parts) >= 5:
            sig_type = parts[1]
            width = int(parts[2])
            sig_id = parts[3]
            sig_name = parts[4]
            sig_id_to_name[sig_id] = sig_name
            sig_id_to_width[sig_id] = width
            sig_id_to_type[sig_id] = sig_type

# ─── 找到 $dumpvars 段结束位置, 只对 $end 之后的时间序列数据解析 ───
in_dumpvars = False
dumpvars_depth = 0
time_series_start = 0
for i, l in enumerate(lines):
    s = l.strip()
    if s == "$dumpvars":
        in_dumpvars = True
        dumpvars_depth = 1
    elif in_dumpvars:
        if s.startswith("$"):
            if s.startswith("$end"):
                dumpvars_depth -= 1
                if dumpvars_depth == 0:
                    in_dumpvars = False
                    time_series_start = i + 1
            else:
                dumpvars_depth += 1

# ─── 解析时间序列 ───
cur_time = 0
sig_state = {}  # 当前信号状态

# 状态机: 跳过 $dumpvars 段, 解析 #time 和 value lines
for i in range(time_series_start, len(lines)):
    s = lines[i].strip()
    if not s:
        continue
    if s.startswith("#"):
        try:
            cur_time = int(s[1:])
        except ValueError:
            pass
        continue
    if s.startswith("$"):
        continue
    # 解析 value line
    if s[0] in "01xz":
        # 1-bit scalar
        val = s[0]
        sig_id = s[1:]
        if sig_id in sig_id_to_name:
            sig_state[sig_id] = (cur_time, val)
    elif s.startswith("b"):
        # 多 bit binary: b<bits> <id>
        m = re.match(r"^b([01xz]+)\s+(\S+)$", s)
        if m:
            bits, sig_id = m.group(1), m.group(2)
            val = int(bits.replace("x", "0").replace("z", "0"), 2) if all(c in "01" for c in bits.replace("x", "0").replace("z", "0")) else 0
            sig_state[sig_id] = (cur_time, val)
    else:
        # 可能是 integer 的 ASCII 形式
        m = re.match(r"^(\S+)\s+(\S+)$", s)
        if m:
            val_str, sig_id = m.group(1), m.group(2)
            if sig_id in sig_id_to_name and sig_id_to_type.get(sig_id) == "integer":
                try:
                    sig_state[sig_id] = (cur_time, int(val_str))
                except ValueError:
                    pass

# ─── 报告 ───
print("Signals declared:")
for sig_id in ["&", "(", ".", "-", "%", "$", '"', "0", "/", "#"]:
    if sig_id in sig_id_to_name:
        print(f"  '{sig_id}' -> {sig_id_to_name[sig_id]} "
              f"(width={sig_id_to_width[sig_id]}, type={sig_id_to_type[sig_id]})")
print()

# 时间戳范围
ts_list = [int(l.strip()[1:]) for l in lines if l.strip().startswith("#") and l.strip()[1:].isdigit()]
print(f"Time markers: {len(ts_list)}")
if ts_list:
    print(f"  Range: {ts_list[0]} ps - {ts_list[-1]} ps")
    print(f"  Duration: {(ts_list[-1] - ts_list[0]) / 1e6:.3f} us")
print()

# 最终状态
print("Final state of key signals:")
key_map = {
    "pass_count": "0",
    "fail_count": "/",
    "total_cycles": "1",
    "done_count": "%",
    "task_valid_in": ".",
    "task_ready": '"',
}
for sig_name, sig_id in key_map.items():
    if sig_id in sig_state:
        t, v = sig_state[sig_id]
        print(f"  {sig_name:20s} = {v}  (last update: t={t} ps)")
print()

# done_count 变化
done_states = [(t, v) for sig_id, (t, v) in sig_state.items() if sig_id == "%"]
print("done_count transitions:")
for t, v in done_states:
    print(f"  t = {t:>8} ps  done_count = {v}")
print()

# task_valid_in 上升沿
tv_states = [v for sig_id, (t, v) in sig_state.items() if sig_id == "."]
print(f"task_valid_in final state: {tv_states[-1] if tv_states else 'N/A'}")
print()

# ─── 验证 ───
print("=" * 60)
checks = []
# 检查 1: pass_count final
if "0" in sig_state and "0" in sig_id_to_name and sig_id_to_name["0"] == "pass_count":
    if sig_state["0"][1] == 13:
        checks.append(("pass_count = 13", True))
    else:
        checks.append((f"pass_count = {sig_state['0'][1]} (expected 13)", False))
# 检查 2: fail_count = 0
if "/" in sig_state and "fail_count" in sig_id_to_name.values():
    if sig_state["/"][1] == 0:
        checks.append(("fail_count = 0", True))
    else:
        checks.append((f"fail_count = {sig_state['/'][1]} (expected 0)", False))
# 检查 3: done_count 到达 8
if "%" in sig_state:
    max_done = max(v for _, v in done_states)
    if max_done >= 8:
        checks.append((f"done_count reached {max_done} (>=8)", True))
    else:
        checks.append((f"done_count max = {max_done} (expected >=8)", False))
# 检查 4: 时间戳范围
if ts_list and ts_list[-1] > 1000000:  # > 1 us
    checks.append((f"simulation duration {ts_list[-1]} ps (> 1us)", True))
else:
    checks.append((f"simulation too short: {ts_list[-1] if ts_list else 0} ps", False))

for desc, ok in checks:
    mark = "[OK]" if ok else "[FAIL]"
    print(f"  {mark}  {desc}")
all_pass = all(ok for _, ok in checks)
print()
print("=" * 60)
if all_pass:
    print("F1 波形验证: 全部通过")
else:
    print("F1 波形验证: 部分未通过")
print("=" * 60)
