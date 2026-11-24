#!/usr/bin/env python3
"""
test_pcu_mesh_cycle.py — 256 PCU Mesh 周期级仿真器自检 (B1)
================================================================
验证 qis_sim_cycle.py 中新增的 PCUMeshModel 是否与 RTL 行为一致

测试项:
  1. Reset 状态 - done_count = 0, 所有 PCU 处于 IDLE
  2. 单任务分派 (ADD) - PCU 0 计算 100+200=300, 4 周期后 done
  3. 单任务分派 (MUL) - PCU 127 计算 13*17=221
  4. 多 PCU 突发分派 - 5 个 PCU 独立计算
  5. done_count 累加 - 每次 done 边沿后递增
  6. Query 接口 - 读取 PCU result
  7. 异步复位 - 复位后 done_count 清零
  8. 极端值 - 0xFFFF 操作数
"""
import sys
from pathlib import Path

# 添加 sim 目录到 path
sys.path.insert(0, str(Path(__file__).parent))

from qis_sim_cycle import (
    PCUMeshModel, PCUTileModel, PCUDispatcherModel, PCUCollectorModel,
    _pcu_alu, PCU_OP_ADD, PCU_OP_SUB, PCU_OP_MUL, PCU_OP_XOR, PCU_OP_AND, PCU_OP_OR
)


def test_pcu_tile_fsm():
    """单 PCU Tile FSM 时序验证"""
    print("=" * 60)
    print("  Test 1: PCU Tile FSM 时序")
    print("=" * 60)
    tile = PCUTileModel(pcu_id=0)
    # FSM 路径: IDLE→FETCH→EXEC→WRITEBACK→DONE
    expected_states = [
        (0, PCUTileModel.S_IDLE),
    ]
    # 复位
    tile.step(clk_edge=True, rst_n=0, cycle=0)
    assert tile.state == PCUTileModel.S_IDLE
    assert tile.done == 0
    assert tile.result == 0
    print("  [PASS] 复位 → IDLE, done=0, result=0")

    # 释放复位
    tile.step(clk_edge=True, rst_n=1, cycle=1)
    assert tile.state == PCUTileModel.S_IDLE
    print("  [PASS] 释放复位 → 仍 IDLE")

    # 启动: cycle 2, start=1
    tile.set_inputs(start=1, opcode=PCU_OP_ADD, operand_a=100, operand_b=200)
    tile.step(clk_edge=True, rst_n=1, cycle=2)
    # 在 S_IDLE 看到 start=1, 进入 S_FETCH
    assert tile.state == PCUTileModel.S_FETCH, f"expected S_FETCH, got {tile.state}"
    print(f"  [PASS] cycle 2 (start=1) → S_FETCH (state={tile.state})")

    # cycle 3: FETCH → EXEC
    tile.set_inputs(start=0)
    tile.step(clk_edge=True, rst_n=1, cycle=3)
    assert tile.state == PCUTileModel.S_EXEC, f"expected S_EXEC, got {tile.state}"
    print(f"  [PASS] cycle 3 → S_EXEC (state={tile.state})")

    # cycle 4: EXEC → WRITEBACK (acc = 300)
    tile.step(clk_edge=True, rst_n=1, cycle=4)
    assert tile.state == PCUTileModel.S_WRITEBACK
    assert tile.acc == 300, f"expected acc=300, got {tile.acc}"
    print(f"  [PASS] cycle 4 → S_WRITEBACK, acc=0x{tile.acc:x}")

    # cycle 5: WRITEBACK → DONE (result = 300)
    tile.step(clk_edge=True, rst_n=1, cycle=5)
    assert tile.state == PCUTileModel.S_DONE
    assert tile.result == 300, f"expected result=300, got {tile.result}"
    print(f"  [PASS] cycle 5 → S_DONE, result=0x{tile.result:x}")

    # cycle 6: DONE → IDLE (done=1)
    tile.step(clk_edge=True, rst_n=1, cycle=6)
    assert tile.state == PCUTileModel.S_IDLE
    assert tile.done == 1, f"expected done=1, got {tile.done}"
    print(f"  [PASS] cycle 6 → IDLE, done=1")

    # cycle 7: done 清零
    tile.step(clk_edge=True, rst_n=1, cycle=7)
    assert tile.done == 0
    print(f"  [PASS] cycle 7 → done 清零")
    print()
    return True


def test_pcu_alu():
    """ALU 运算验证"""
    print("=" * 60)
    print("  Test 2: PCU ALU 运算")
    print("=" * 60)
    cases = [
        (PCU_OP_ADD, 100, 200, 300),
        (PCU_OP_ADD, 0xFFFF, 1, 0x10000 & 0xFFFFFFFF),
        (PCU_OP_SUB, 500, 100, 400),
        (PCU_OP_MUL, 13, 17, 221),
        (PCU_OP_MUL, 0xFFFF, 0xFFFF, 0xFFFE0001),
        (PCU_OP_XOR, 0xAAAA, 0x5555, 0xFFFF),
        (PCU_OP_AND, 0xFFFF, 0x0F0F, 0x0F0F),
        (PCU_OP_OR,  0x00F0, 0x0F00, 0x0FF0),
    ]
    for op, a, b, expected in cases:
        result = _pcu_alu(op, a, b)
        ok = result == expected
        mark = "[PASS]" if ok else "[FAIL]"
        op_name = ['ADD', 'SUB', 'MUL', 'SHL', 'SHR', 'XOR', 'AND', 'OR'][op]
        print(f"  {mark} {op_name}({a:#x}, {b:#x}) = 0x{result:08x} (expected 0x{expected:08x})")
        if not ok:
            return False
    print()
    return True


def test_dispatcher():
    """Dispatcher 单任务分派验证"""
    print("=" * 60)
    print("  Test 3: Dispatcher 单任务分派")
    print("=" * 60)
    disp = PCUDispatcherModel(n_pcu=16)
    # 复位
    disp.step(clk_edge=True, rst_n=0, cycle=0)
    assert disp.task_ready == 0
    print("  [PASS] 复位 → task_ready=0")

    # 启动: target=5, op=ADD, a=10, b=20
    disp.set_inputs(task_valid_in=1, task_opcode=PCU_OP_ADD,
                    task_operand_a=10, task_operand_b=20,
                    task_target_pcu=5)
    disp.step(clk_edge=True, rst_n=1, cycle=1)
    assert disp.task_ready == 1, f"expected task_ready=1, got {disp.task_ready}"
    assert disp.pcu_starts[5] == 1, f"expected pcu_starts[5]=1, got {disp.pcu_starts[5]}"
    assert sum(disp.pcu_starts) == 1, f"expected exactly 1 active, got {sum(disp.pcu_starts)}"
    assert disp.pcu_opcodes[5] == PCU_OP_ADD
    assert disp.pcu_opas[5] == 10
    assert disp.pcu_opbs[5] == 20
    print(f"  [PASS] task_valid=1, target=5 → pcu_starts[5]=1, ready=1, op=ADD")

    # 拉低 valid
    disp.set_inputs(task_valid_in=0)
    disp.step(clk_edge=True, rst_n=1, cycle=2)
    assert disp.task_ready == 0
    assert sum(disp.pcu_starts) == 0
    print(f"  [PASS] task_valid=0 → 全部清零")
    print()
    return True


def test_collector():
    """Collector done_count 累加验证"""
    print("=" * 60)
    print("  Test 4: Collector done_count 累加")
    print("=" * 60)
    col = PCUCollectorModel(n_pcu=4)
    # 复位
    col.step(clk_edge=True, rst_n=0, cycle=0)
    assert col.done_count == 0
    print("  [PASS] 复位 → done_count=0")

    # 释放复位
    col.step(clk_edge=True, rst_n=1, cycle=1)
    assert col.done_count == 0
    print("  [PASS] 释放复位 → done_count 仍 0")

    # 1 个 PCU done
    col.set_inputs(
        pcu_dones=[0, 1, 0, 0],
        pcu_results=[0, 0x42, 0, 0]
    )
    col.step(clk_edge=True, rst_n=1, cycle=2)
    assert col.done_count == 1, f"expected done_count=1, got {col.done_count}"
    print(f"  [PASS] cycle 2: 1 个 done 边沿 → done_count=1")

    # 2 个 PCU 同时 done (但只有 1 个是上升沿)
    col.set_inputs(
        pcu_dones=[1, 1, 0, 0],
        pcu_results=[0x11, 0x22, 0, 0]
    )
    col.step(clk_edge=True, rst_n=1, cycle=3)
    # PCU 0 从 0→1 上升沿 (+1), PCU 1 维持 1 (不计), 总计 +1
    assert col.done_count == 2, f"expected done_count=2, got {col.done_count}"
    print(f"  [PASS] cycle 3: 1 个新 done 上升沿 → done_count=2")

    # 查询 PCU 1
    col.set_inputs(
        pcu_dones=[0, 0, 0, 0],
        pcu_results=[0, 0x42, 0, 0],
        query_pcu_id=1
    )
    col.step(clk_edge=True, rst_n=1, cycle=4)
    assert col.query_result == 0x42, f"expected query_result=0x42, got 0x{col.query_result:x}"
    assert col.query_valid == 1
    print(f"  [PASS] cycle 4: query_pcu_id=1 → result=0x{col.query_result:x}")

    # 异步复位
    col.step(clk_edge=True, rst_n=0, cycle=5)
    assert col.done_count == 0
    print(f"  [PASS] 异步复位 → done_count=0")
    print()
    return True


def test_pcu_mesh_integration():
    """PCU Mesh 顶层集成测试"""
    print("=" * 60)
    print("  Test 5: 256 PCU Mesh 集成 (16x16)")
    print("=" * 60)
    mesh = PCUMeshModel(mesh_w=16, mesh_h=16)
    assert mesh.n_pcu == 256

    # 复位 3 周期
    for c in range(3):
        mesh.step(clk_edge=True, rst_n=0, cycle=c)
    snap = mesh.snapshot()
    assert snap['done_count'] == 0
    assert snap['n_pcu_done_cycle'] == 0
    print(f"  [PASS] 复位 3 周期 → done_count=0, all PCU IDLE")

    # 释放复位
    mesh.step(clk_edge=True, rst_n=1, cycle=3)
    print(f"  [PASS] 释放复位")

    # Test 1: 分派 ADD 到 PCU 0
    print(f"\n  --- 分派测试 1: PCU[0] ADD(100, 200) ---")
    mesh.set_inputs(task_valid_in=1, task_opcode=PCU_OP_ADD,
                    task_operand_a=100, task_operand_b=200, task_target_pcu=0)
    # cycle 4: IDLE → FETCH
    mesh.step(clk_edge=True, rst_n=1, cycle=4)
    # cycle 5: FETCH → EXEC
    mesh.step(clk_edge=True, rst_n=1, cycle=5)
    # cycle 6: EXEC → WRITEBACK (acc=300)
    mesh.step(clk_edge=True, rst_n=1, cycle=6)
    assert mesh.tiles[0].acc == 300, f"expected acc=300, got {mesh.tiles[0].acc}"
    # cycle 7: WRITEBACK → DONE
    mesh.step(clk_edge=True, rst_n=1, cycle=7)
    # cycle 8: DONE → IDLE (done=1, result=300)
    mesh.step(clk_edge=True, rst_n=1, cycle=8)
    snap = mesh.snapshot()
    assert snap['done_count'] == 1, f"expected done_count=1, got {snap['done_count']}"
    assert mesh.tiles[0].result == 300
    print(f"  [PASS] cycle 8: done_count=1, PCU[0].result=0x{mesh.tiles[0].result:x}")

    # 查询 PCU 0
    mesh.set_inputs(query_pcu_id=0)
    mesh.step(clk_edge=True, rst_n=1, cycle=9)
    assert mesh.collector.query_result == 300
    print(f"  [PASS] cycle 9: query_pcu_id=0 → 0x{mesh.collector.query_result:x}")

    # Test 2: 分派 MUL 到 PCU 127
    print(f"\n  --- 分派测试 2: PCU[127] MUL(13, 17) ---")
    mesh.set_inputs(task_valid_in=1, task_opcode=PCU_OP_MUL,
                    task_operand_a=13, task_operand_b=17, task_target_pcu=127)
    for c in range(10, 15):
        mesh.step(clk_edge=True, rst_n=1, cycle=c)
    # 13*17 = 221
    assert mesh.tiles[127].result == 221, f"expected PCU[127].result=221, got {mesh.tiles[127].result}"
    assert mesh.collector.done_count == 2
    print(f"  [PASS] cycle 14: PCU[127].result=0x{mesh.tiles[127].result:x}, done_count=2")

    # Test 3: 异步复位清零
    print(f"\n  --- 异步复位 ---")
    mesh.step(clk_edge=True, rst_n=0, cycle=15)
    assert mesh.collector.done_count == 0
    print(f"  [PASS] 异步复位 → done_count=0")
    print()
    return True


def test_pcu_mesh_burst():
    """突发分派: 5 个 PCU 独立计算"""
    print("=" * 60)
    print("  Test 6: 突发分派 5 个 PCU")
    print("=" * 60)
    mesh = PCUMeshModel(mesh_w=16, mesh_h=16)
    # 复位
    for c in range(3):
        mesh.step(clk_edge=True, rst_n=0, cycle=c)
    mesh.step(clk_edge=True, rst_n=1, cycle=3)

    # 分派序列 (顺序触发, 但每个 PCU 独立 FSM)
    # 注意: 当前 dispatcher 单任务透传, 所以 5 个任务需分 5 周期派发
    tasks = [
        (0,   PCU_OP_ADD, 1, 2, 3),       # ADD
        (64,  PCU_OP_MUL, 7, 8, 56),      # MUL
        (128, PCU_OP_XOR, 0xAA, 0x55, 0xFF),
        (192, PCU_OP_AND, 0xFFFF, 0x0F0F, 0x0F0F),
        (100, PCU_OP_OR,  0x00F0, 0x0F00, 0x0FF0),
    ]
    cycle = 4
    for pcu_id, op, a, b, expected in tasks:
        # 分派
        mesh.set_inputs(task_valid_in=1, task_opcode=op,
                        task_operand_a=a, task_operand_b=b, task_target_pcu=pcu_id)
        mesh.step(clk_edge=True, rst_n=1, cycle=cycle)
        cycle += 1
        # FSM: IDLE→FETCH→EXEC→WRITEBACK→DONE→IDLE
        # IDLE 见到 start=1 → FETCH
        # 等 4 周期到 done
        for _ in range(4):
            mesh.set_inputs(task_valid_in=0)
            mesh.step(clk_edge=True, rst_n=1, cycle=cycle)
            cycle += 1
        # 此时 done_count 应当递增, result 等于预期
        actual = mesh.tiles[pcu_id].result
        ok = actual == expected
        mark = "[PASS]" if ok else "[FAIL]"
        op_name = ['ADD', 'SUB', 'MUL', 'SHL', 'SHR', 'XOR', 'AND', 'OR'][op]
        print(f"  {mark} PCU[{pcu_id:3d}] {op_name}({a:#x}, {b:#x}) = 0x{actual:08x} (expect 0x{expected:08x})")
        if not ok:
            return False
    # done_count 应当 = 5
    final = mesh.collector.done_count
    assert final == 5, f"expected done_count=5, got {final}"
    print(f"\n  [PASS] done_count = {final}")
    print()
    return True


def main():
    print()
    print("╔════════════════════════════════════════════════════════════╗")
    print("║  B1: PCU Mesh 周期级仿真器自检                              ║")
    print("╚════════════════════════════════════════════════════════════╝")
    print()

    results = []
    results.append(("PCU Tile FSM", test_pcu_tile_fsm()))
    results.append(("PCU ALU", test_pcu_alu()))
    results.append(("Dispatcher", test_dispatcher()))
    results.append(("Collector", test_collector()))
    results.append(("PCU Mesh 集成", test_pcu_mesh_integration()))
    results.append(("PCU Mesh 突发分派", test_pcu_mesh_burst()))

    print("=" * 60)
    print("  总结")
    print("=" * 60)
    pass_count = sum(1 for _, ok in results if ok)
    fail_count = sum(1 for _, ok in results if not ok)
    for name, ok in results:
        mark = "[PASS]" if ok else "[FAIL]"
        print(f"  {mark}  {name}")
    print()
    print(f"  PASS: {pass_count}, FAIL: {fail_count}")
    print("=" * 60)
    if fail_count == 0:
        print("  B1 PCU Mesh 周期级模型: 全部自检通过")
    else:
        print(f"  B1 PCU Mesh 周期级模型: {fail_count} 项未通过")
    print("=" * 60)
    return 0 if fail_count == 0 else 1


if __name__ == "__main__":
    sys.exit(main())
