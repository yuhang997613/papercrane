"""
任务 4 测试: WATT/ELNN 量子认知桥接
"""

import sys
import torch
from pathlib import Path

project_root = Path(__file__).parent.parent
sys.path.insert(0, str(project_root))
sys.path.insert(0, str(project_root / 'wave_domain'))

from papercrane.watt_elnn_quantum_bridge import (
    WATTSimulator, WATTBlock, WATTConfig,
    ELNNModulator, WATTELNNQuantumBridge
)


def test_watt_block():
    """测试 WATT 单个 block"""
    print("\n=== 测试 WATTBlock ===")
    cfg = WATTConfig(d_model=64, n_layers=1)
    block = WATTBlock(cfg)

    x = torch.randn(2, 8, 64)  # [B, L, D]
    re, im = block.forward(x)
    assert re.shape == x.shape
    assert im.shape == x.shape
    print(f"  ✓ re shape: {re.shape}, im shape: {im.shape}")
    return True


def test_watt_simulator():
    """测试 WATT 完整模拟器"""
    print("\n=== 测试 WATTSimulator ===")
    cfg = WATTConfig(vocab_size=100, d_model=64, n_layers=2)
    watt = WATTSimulator(cfg)

    tokens = torch.randint(0, 100, (2, 16))  # [B, L]
    re, im = watt.encode(tokens)
    assert re.shape == (2, 16, 64)
    assert im.shape == (2, 16, 64)

    cwt = watt.to_wave_tensor(re, im)
    assert cwt.amplitude.shape == re.shape
    print(f"  ✓ encode 输出: re={re.shape}, im={im.shape}")
    print(f"  ✓ 复波张量: amp shape={cwt.amplitude.shape}")
    return True


def test_elnn_modulator():
    """测试 ELNN 调制器"""
    print("\n=== 测试 ELNNModulator ===")
    from wave_domain.core.wave_tensor import ComplexWaveTensor

    elnn = ELNNModulator(input_dim=64, emotion_dim=8)
    amp = torch.rand(1, 64)
    phase = torch.rand(1, 64) * 2 * 3.14159 - 3.14159
    cwt = ComplexWaveTensor(amplitude=amp, phase=phase)

    enhanced, state = elnn.forward(cwt)
    assert enhanced.amplitude.shape == cwt.amplitude.shape
    # emotion_vector 是 input_dim 维 (因为最后一层输出 input_dim)
    assert state.emotion_vector.shape == (64,)

    # 测试情感提示
    hint = torch.rand(8)
    enhanced2, state2 = elnn.forward(cwt, emotion_hint=hint)
    print(f"  ✓ ELNN 调制输出 shape: {enhanced.amplitude.shape}")
    print(f"  ✓ 情感向量范数: {state.emotion_vector.norm().item():.4f}")
    print(f"  ✓ 情感调制强度: {state.modulation_strength}")
    return True


def test_watt_elnn_bridge():
    """测试 WATT+ELNN 完整桥接"""
    print("\n=== 测试 WATT/ELNN 完整桥接 ===")
    cfg = WATTConfig(vocab_size=200, d_model=64, n_layers=2)
    bridge = WATTELNNQuantumBridge(cfg, enable_cognitive=True, enable_quantum=False)

    tokens = torch.randint(0, 200, (1, 8))
    hint = torch.rand(8)
    result = bridge.forward(tokens, emotion_hint=hint, task_difficulty=0.6)

    # 验证各阶段
    assert 'stages' in result
    assert 'watt_encode' in result['stages']
    assert 'cognitive_moe' in result['stages']
    assert 'elnn_modulation' in result['stages']
    assert 'three_layer' in result['stages']
    assert 'cpbl' in result['stages']

    print(f"  ✓ 阶段数: {len(result['stages'])}")
    print(f"  ✓ WATT 编码: amp shape {result['stages']['watt_encode']['amplitude_shape']}")
    print(f"  ✓ 认知域: {result['stages']['cognitive_moe']['top_domains']}")
    print(f"  ✓ 三层层: {result['stages']['three_layer']['selected_layer']}")
    print(f"  ✓ CPBL 成功率: {result['stages']['cpbl']['success_rate']:.2%}")
    print(f"  ✓ 总时间: {result['total_time_ms']:.2f} ms")
    return True


def test_bridge_without_cognitive():
    """测试无认知组件的纯 WATT+ELNN"""
    print("\n=== 测试 WATT/ELNN (无认知组件) ===")
    cfg = WATTConfig(d_model=64, n_layers=1)
    bridge = WATTELNNQuantumBridge(
        cfg, enable_cognitive=False, enable_quantum=False
    )

    tokens = torch.randint(0, 50, (1, 4))
    result = bridge.forward(tokens)

    # 应该有 watt_encode 和 elnn_modulation
    assert 'watt_encode' in result['stages']
    assert 'elnn_modulation' in result['stages']
    # 不应有 cognitive_moe/three_layer/cpbl
    assert 'cognitive_moe' not in result['stages']
    print(f"  ✓ 简化模式 (无认知层) 工作正常")
    return True


def test_bridge_emotion_variation():
    """测试不同情感提示的影响"""
    print("\n=== 测试情感调制变化 ===")
    cfg = WATTConfig(d_model=64, n_layers=1)
    bridge = WATTELNNQuantumBridge(cfg, enable_cognitive=False)

    tokens = torch.randint(0, 50, (1, 4))
    outputs = []
    for emo_idx in range(4):
        hint = torch.zeros(8)
        hint[emo_idx] = 1.0
        result = bridge.forward(tokens, emotion_hint=hint)
        outputs.append(result['stages']['elnn_modulation']['emotion_vector_norm'])

    print(f"  ✓ 情感范数变化: {[f'{v:.3f}' for v in outputs]}")
    # 验证情感调制有差异
    assert not all(abs(v - outputs[0]) < 0.01 for v in outputs), \
        "情感调制应该有差异"
    print(f"  ✓ 情感调制区分度: 良好")
    return True


if __name__ == "__main__":
    print("=" * 60)
    print("任务 4: WATT/ELNN 量子认知桥接测试")
    print("=" * 60)

    tests = [
        ("WATTBlock", test_watt_block),
        ("WATTSimulator", test_watt_simulator),
        ("ELNNModulator", test_elnn_modulator),
        ("完整桥接 (含认知层)", test_watt_elnn_bridge),
        ("简化模式 (无认知层)", test_bridge_without_cognitive),
        ("情感调制变化", test_bridge_emotion_variation),
    ]

    passed = 0
    for name, fn in tests:
        try:
            if fn():
                passed += 1
                print(f"  [PASS] {name}")
        except Exception as e:
            print(f"  [ERROR] {name}: {e}")
            import traceback
            traceback.print_exc()

    print("\n" + "=" * 60)
    print(f"测试结果: {passed}/{len(tests)} 通过")
    print("=" * 60)
    sys.exit(0 if passed == len(tests) else 1)
