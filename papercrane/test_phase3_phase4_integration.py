"""
Phase 3 & 4 集成测试

测试物理域 MoE、TDA 特征增强、三层认知路由和 CPBL 调度器的完整集成
"""

import sys
import os
import torch
import numpy as np
from pathlib import Path

# 添加项目根目录到路径
project_root = Path(__file__).parent.parent
sys.path.insert(0, str(project_root))
sys.path.insert(0, str(project_root / 'wave_domain'))

from wave_domain.core.wave_tensor import ComplexWaveTensor


def create_test_wave_tensor(batch_size: int = 1, dim: int = 32) -> ComplexWaveTensor:
    """创建测试用的复波张量"""
    amp = torch.rand(batch_size, dim)
    phase = torch.rand(batch_size, dim) * 2 * np.pi - np.pi
    return ComplexWaveTensor(amplitude=amp, phase=phase)


def test_physics_moe():
    """测试物理域 MoE 路由器"""
    print("\n=== 测试物理域 MoE 路由器 ===")
    
    try:
        from papercrane.physics_domain_moe import (
            PhysicsDomainMoERouter, PhysicsMoEConfig, PHYSICS_DOMAINS
        )
        
        # 创建路由器 (禁用 TDA 和弦模拟器以避免依赖问题)
        config = PhysicsMoEConfig(
            n_experts=8,
            tda_enabled=False,
            n_string_modes=16,
            quantum_coupling=False
        )
        router = PhysicsDomainMoERouter(config)
        
        # 创建测试输入
        wave = create_test_wave_tensor(dim=16)
        
        # 路由测试
        result = router.route(wave, physics_context={'gravity': 9.8})
        
        assert 'expert_weights' in result
        assert 'top_experts' in result
        assert 'top_domains' in result
        assert 'result_tensor' in result
        assert len(result['top_experts']) == 2
        assert len(result['top_domains']) == 2
        
        # 验证域映射
        for domain in result['top_domains']:
            assert domain in PHYSICS_DOMAINS.values()
        
        print(f"✓ 物理域 MoE 路由成功")
        print(f"  Top 专家: {result['top_experts']}")
        print(f"  Top 域: {result['top_domains']}")
        print(f"  置信度: {result['confidence']:.4f}")
        
        # 测试各专家算子
        for domain_idx, domain_name in PHYSICS_DOMAINS.items():
            op = router.expert_operators[domain_idx]
            output = op(wave, 0.5, None)
            assert isinstance(output, ComplexWaveTensor)
            print(f"  ✓ {domain_name} 专家算子正常")
        
        print("✓ 物理域 MoE 测试通过")
        return True
        
    except Exception as e:
        print(f"✗ 物理域 MoE 测试失败: {e}")
        import traceback
        traceback.print_exc()
        return False


def test_tda_extractor():
    """测试 TDA 特征提取器"""
    print("\n=== 测试 TDA 特征提取器 ===")
    
    try:
        from papercrane.tda_quantum_bridge import (
            TDAFeatureExtractor, TDAConfig, TopologicalFeature
        )
        
        # 创建提取器
        config = TDAConfig(
            n_bins=16,
            n_persistence_levels=8,
            quantum_enhanced=False
        )
        extractor = TDAFeatureExtractor(config)
        
        # 创建测试输入
        wave = create_test_wave_tensor(dim=32)
        
        # 提取特征
        features = extractor.extract(wave)
        
        assert features.shape[0] == 64
        assert not torch.isnan(features).any()
        assert not torch.isinf(features).any()
        
        print(f"✓ TDA 特征提取成功")
        print(f"  特征维度: {features.shape}")
        print(f"  特征均值: {features.mean().item():.4f}")
        
        # 测试持久性图
        diagram = extractor.compute_persistence_diagram(wave)
        assert isinstance(diagram, list)
        print(f"  持久性图点数: {len(diagram)}")
        
        print("✓ TDA 特征提取器测试通过")
        return True
        
    except Exception as e:
        print(f"✗ TDA 特征提取器测试失败: {e}")
        import traceback
        traceback.print_exc()
        return False


def test_string_modes():
    """测试弦振动模式模拟器"""
    print("\n=== 测试弦振动模式模拟器 ===")
    
    try:
        from papercrane.string_modes import (
            StringModeSimulator, StringModeConfig
        )
        
        # 创建模拟器
        config = StringModeConfig(
            n_modes=16,
            string_type="open",
            tension=1.0
        )
        simulator = StringModeSimulator(config)
        
        # 测试振动
        amp = torch.rand(32)
        phase = torch.rand(32) * 2 * np.pi
        
        result = simulator.vibrate(amp, phase, coupling=0.5, time_step=0.1)
        
        assert 'amplitude' in result
        assert 'phase' in result
        assert result['amplitude'].shape == amp.shape
        assert result['phase'].shape == phase.shape
        
        print(f"✓ 弦振动模拟成功")
        print(f"  模式数: {simulator.n_modes}")
        print(f"  输出振幅形状: {result['amplitude'].shape}")
        
        # 测试质量谱
        mass_spectrum = simulator.get_mass_spectrum()
        assert mass_spectrum.shape[0] == simulator.n_modes
        print(f"  质量谱范围: [{mass_spectrum.min().item():.4f}, {mass_spectrum.max().item():.4f}]")
        
        # 测试配分函数
        partition = simulator.get_partition_function(temperature=1.0)
        assert partition > 0
        print(f"  配分函数: {partition:.4f}")
        
        # 测试 Hagedorn 温度
        t_hagedorn = simulator.hagedorn_temperature()
        assert t_hagedorn > 0
        print(f"  Hagedorn 温度: {t_hagedorn:.4f}")
        
        print("✓ 弦振动模式模拟器测试通过")
        return True
        
    except Exception as e:
        print(f"✗ 弦振动模式模拟器测试失败: {e}")
        import traceback
        traceback.print_exc()
        return False


def test_three_layer_router():
    """测试三层认知路由器"""
    print("\n=== 测试三层认知路由器 ===")
    
    try:
        from papercrane.three_layer_cognitive_router import (
            ThreeLayerCognitiveRouter, ThreeLayerConfig, COGNITIVE_LAYERS
        )
        
        # 创建路由器
        config = ThreeLayerConfig(
            reflexive_experts=4,
            deliberative_experts=8,
            meta_experts=4,
            enable_quantum=False,
            routing_strategy="adaptive"
        )
        router = ThreeLayerCognitiveRouter(config)
        
        # 创建测试输入
        wave = create_test_wave_tensor(dim=32)
        
        # 路由测试
        result = router.route(wave, task_context={'difficulty': 0.5, 'time_budget_ms': 100})
        
        assert 'selected_layer' in result
        assert 'layer_name' in result
        assert 'layer_weights' in result
        assert 'layer_result' in result
        assert 'meta_evaluation' in result
        assert result['layer_name'] in COGNITIVE_LAYERS.values()
        
        print(f"✓ 三层认知路由成功")
        print(f"  选择层: {result['layer_name']} (L{result['selected_layer']})")
        print(f"  路由时间: {result['routing_time_ms']:.2f} ms")
        print(f"  元认知置信度: {result['meta_evaluation']['confidence']:.4f}")
        
        # 测试不同难度
        for difficulty in [0.1, 0.5, 0.9]:
            result = router.route(
                wave, 
                task_context={'difficulty': difficulty, 'time_budget_ms': 100}
            )
            print(f"  难度 {difficulty:.1f} → 层: {result['layer_name']}")
        
        # 测试统计
        stats = router.get_layer_stats()
        print(f"  总路由次数: {router.state.total_routings}")
        
        print("✓ 三层认知路由器测试通过")
        return True
        
    except Exception as e:
        print(f"✗ 三层认知路由器测试失败: {e}")
        import traceback
        traceback.print_exc()
        return False


def test_cpbl_scheduler():
    """测试 CPBL 调度器"""
    print("\n=== 测试 CPBL 调度器 ===")
    
    try:
        from papercrane.cpbl_scheduler import (
            CPBLScheduler, CPBLConfig, CognitiveTask, TaskPriority, TaskStatus
        )
        
        # 创建调度器
        config = CPBLConfig(
            max_tasks=32,
            enable_quantum_schedule=False,
            meta_reflection_interval=5
        )
        scheduler = CPBLScheduler(config)
        
        # 提交任务
        tasks = []
        for i in range(5):
            priority = [TaskPriority.CRITICAL, TaskPriority.HIGH, TaskPriority.MEDIUM, 
                       TaskPriority.LOW, TaskPriority.HIGH][i]
            task = CognitiveTask(
                task_id=f"task_{i}",
                description=f"Test task {i}",
                priority=priority,
                target_layer=i % 3,
                time_budget_ms=100.0
            )
            task_id = scheduler.submit_task(task)
            tasks.append(task_id)
        
        print(f"✓ 提交 {len(tasks)} 个任务")
        
        # 调度并完成任务
        completed = 0
        while True:
            task = scheduler.schedule_next()
            if task is None:
                break
            
            # 模拟任务完成
            result = {'output': 'success'}
            scheduler.complete_task(task.task_id, result, success=True)
            completed += 1
        
        print(f"✓ 完成 {completed} 个任务")
        
        # 测试系统状态
        status = scheduler.get_system_status()
        print(f"  成功率: {status['success_rate']:.2%}")
        print(f"  资源使用: QSQL {status['resource_usage']['qsql_capacity']:.2f}")
        
        # 测试路由建议
        features = torch.rand(128)
        recommendation = scheduler.get_routing_recommendation(features)
        print(f"  路由推荐: 层 {recommendation['recommended_layer']}")
        print(f"  估计难度: {recommendation['estimated_difficulty']:.4f}")
        
        print("✓ CPBL 调度器测试通过")
        return True
        
    except Exception as e:
        print(f"✗ CPBL 调度器测试失败: {e}")
        import traceback
        traceback.print_exc()
        return False


def test_full_integration():
    """测试 Phase 3 + Phase 4 完整集成"""
    print("\n=== 测试 Phase 3 + Phase 4 完整集成 ===")
    
    try:
        from papercrane.physics_domain_moe import PhysicsDomainMoERouter, PhysicsMoEConfig
        from papercrane.three_layer_cognitive_router import ThreeLayerCognitiveRouter, ThreeLayerConfig
        from papercrane.cpbl_scheduler import CPBLScheduler, CPBLConfig, CognitiveTask, TaskPriority
        
        # 1. 物理域 MoE 处理
        print("1. 物理域 MoE 处理...")
        physics_config = PhysicsMoEConfig(
            n_experts=8,
            tda_enabled=False,
            quantum_coupling=False
        )
        physics_router = PhysicsDomainMoERouter(physics_config)
        
        wave = create_test_wave_tensor(dim=32)
        physics_result = physics_router.route(wave)
        print(f"   ✓ 物理域路由: {physics_result['top_domains']}")
        
        # 2. 三层认知路由
        print("2. 三层认知路由...")
        cognitive_config = ThreeLayerConfig(
            enable_quantum=False,
            routing_strategy="adaptive"
        )
        cognitive_router = ThreeLayerCognitiveRouter(cognitive_config)
        
        cognitive_result = cognitive_router.route(
            physics_result['result_tensor'],
            task_context={'difficulty': 0.6, 'time_budget_ms': 200}
        )
        print(f"   ✓ 认知路由: {cognitive_result['layer_name']}")
        
        # 3. CPBL 调度
        print("3. CPBL 调度...")
        cpbl_config = CPBLConfig(
            enable_quantum_schedule=False,
            meta_reflection_interval=3
        )
        scheduler = CPBLScheduler(cpbl_config)
        
        task = CognitiveTask(
            task_id="integration_test",
            description="Phase 3+4 Integration Test",
            priority=TaskPriority.HIGH,
            target_layer=cognitive_result['selected_layer']
        )
        scheduler.submit_task(task)
        
        scheduled_task = scheduler.schedule_next()
        if scheduled_task:
            scheduler.complete_task(scheduled_task.task_id, {
                'physics': physics_result,
                'cognitive': cognitive_result
            }, success=True)
        
        status = scheduler.get_system_status()
        print(f"   ✓ 调度完成，成功率: {status['success_rate']:.2%}")
        
        print("\n✓ Phase 3 + Phase 4 完整集成测试通过")
        return True
        
    except Exception as e:
        print(f"✗ Phase 3 + Phase 4 完整集成测试失败: {e}")
        import traceback
        traceback.print_exc()
        return False


if __name__ == "__main__":
    print("=" * 60)
    print("Phase 3 & 4 集成测试")
    print("=" * 60)
    
    results = {
        'physics_moe': test_physics_moe(),
        'tda_extractor': test_tda_extractor(),
        'string_modes': test_string_modes(),
        'three_layer_router': test_three_layer_router(),
        'cpbl_scheduler': test_cpbl_scheduler(),
        'full_integration': test_full_integration(),
    }
    
    print("\n" + "=" * 60)
    print("测试结果汇总")
    print("=" * 60)
    
    all_passed = True
    for test_name, passed in results.items():
        status = "✓ 通过" if passed else "✗ 失败"
        print(f"  {test_name}: {status}")
        if not passed:
            all_passed = False
    
    print("=" * 60)
    if all_passed:
        print("✓ 所有测试通过!")
    else:
        print("✗ 部分测试失败")
    
    sys.exit(0 if all_passed else 1)
