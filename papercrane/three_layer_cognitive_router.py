"""
Phase 4: 三层认知路由架构

三层认知架构:
  L1 - Reflexive Layer (反射层): 快速反应，模式匹配，本能响应
  L2 - Deliberative Layer ( deliberation层): 逻辑推理，规划决策
  L3 - Meta-Cognitive Layer (元认知层): 自我监控，学习优化，策略调整

与量子通信集成:
  - L1: 量子快速路径 (低延迟)
  - L2: 量子纠缠路由 (高可靠性)
  - L3: 量子存储与学习 (QSQL + QVC)
"""

import math
import torch
import time
from dataclasses import dataclass, field
from typing import Dict, List, Optional, Tuple, Any

from wave_domain.core.wave_tensor import ComplexWaveTensor


# 三层认知域定义
COGNITIVE_LAYERS = {
    0: "reflexive",      # L1: 反射层
    1: "deliberative",   # L2: deliberation层
    2: "meta_cognitive", # L3: 元认知层
}


@dataclass
class LayerConfig:
    """认知层配置"""
    name: str
    n_experts: int
    latency_budget_ms: float   # 延迟预算
    quantum_mode: str          # fast_path | entangled | stored
    priority: int              # 0=highest


@dataclass
class CognitiveRoutingState:
    """认知路由状态"""
    current_layer: int = 0
    total_routings: int = 0
    layer_stats: Dict[str, Dict] = field(default_factory=dict)
    quantum_coupling_active: bool = False


@dataclass
class ThreeLayerConfig:
    """三层认知配置"""
    reflexive_experts: int = 4       # L1 专家数 (快速响应)
    deliberative_experts: int = 8    # L2 专家数 (逻辑推理)
    meta_experts: int = 4            # L3 专家数 (元认知)
    enable_quantum: bool = True      # 量子增强开关
    routing_strategy: str = "adaptive"  # adaptive | fixed | learning
    feedback_loop: bool = True       # 反馈循环开关


class ThreeLayerCognitiveRouter:
    """
    三层认知路由器
    
    实现分层认知架构，根据任务复杂度动态选择认知层级。
    支持与量子通信栈深度集成。
    """
    
    def __init__(self, config: Optional[ThreeLayerConfig] = None):
        self.config = config or ThreeLayerConfig()
        self.state = CognitiveRoutingState()
        
        # 各层 Gate 网络
        self.layer_gates = {
            0: torch.nn.Linear(256, self.config.reflexive_experts),    # L1
            1: torch.nn.Linear(256, self.config.deliberative_experts), # L2
            2: torch.nn.Linear(256, self.config.meta_experts),         # L3
        }
        
        # 层间路由决策器
        self.layer_selector = torch.nn.Sequential(
            torch.nn.Linear(256, 64),
            torch.nn.ReLU(),
            torch.nn.Linear(64, 3),  # 输出3个层的权重
            torch.nn.Softmax(dim=-1)
        )
        
        # 元认知反馈网络
        if self.config.feedback_loop:
            self.feedback_net = torch.nn.Linear(
                self.config.meta_experts, 
                self.config.reflexive_experts + self.config.deliberative_experts
            )
        
        # 量子桥接组件
        self.quantum_components = {}
        if self.config.enable_quantum:
            self._init_quantum_bridge()
        
        # 层专家初始化
        self.layer_experts = self._init_layer_experts()
    
    def _init_quantum_bridge(self):
        """初始化量子通信桥接"""
        try:
            from papercrane.tda_quantum_bridge import TDAFeatureExtractor
            self.quantum_components['tda'] = TDAFeatureExtractor()
        except ImportError:
            pass
        
        try:
            from papercrane.physics_domain_moe import PhysicsDomainMoERouter
            self.quantum_components['physics'] = PhysicsDomainMoERouter()
        except ImportError:
            pass
    
    def _init_layer_experts(self) -> Dict[int, List[Dict]]:
        """初始化各层专家"""
        experts = {}
        
        # L1: 反射层专家 (快速模式匹配)
        experts[0] = [
            {'name': 'pattern_match', 'type': 'reflexive'},
            {'name': 'instinct', 'type': 'reflexive'},
            {'name': 'habit', 'type': 'reflexive'},
            {'name': 'reflex', 'type': 'reflexive'},
        ][:self.config.reflexive_experts]
        
        # L2: deliberation层专家 (逻辑推理)
        experts[1] = [
            {'name': 'logical_reasoning', 'type': 'deliberative'},
            {'name': 'planning', 'type': 'deliberative'},
            {'name': 'analysis', 'type': 'deliberative'},
            {'name': 'synthesis', 'type': 'deliberative'},
            {'name': 'evaluation', 'type': 'deliberative'},
            {'name': 'comparison', 'type': 'deliberative'},
            {'name': 'deduction', 'type': 'deliberative'},
            {'name': 'induction', 'type': 'deliberative'},
        ][:self.config.deliberative_experts]
        
        # L3: 元认知层专家 (自我监控)
        experts[2] = [
            {'name': 'self_monitoring', 'type': 'meta'},
            {'name': 'strategy_adjust', 'type': 'meta'},
            {'name': 'learning_optimize', 'type': 'meta'},
            {'name': 'confidence_assess', 'type': 'meta'},
        ][:self.config.meta_experts]
        
        return experts
    
    def route(self, wave_input: ComplexWaveTensor,
              task_context: Optional[Dict] = None) -> Dict:
        """
        三层认知路由
        
        Args:
            wave_input: 输入复波张量
            task_context: 任务上下文 (难度、时间约束等)
            
        Returns:
            路由结果 + 各层专家输出
        """
        start_time = time.time()
        
        # 1. 提取特征
        features = self._extract_features(wave_input)
        
        # 2. 层选择决策
        layer_weights = self.layer_selector(features)
        selected_layer = torch.argmax(layer_weights).item()
        
        # 3. 根据策略选择最终层
        if self.config.routing_strategy == "adaptive":
            selected_layer = self._adaptive_layer_selection(
                layer_weights, task_context
            )
        
        # 4. 执行选中层的路由
        layer_result = self._route_to_layer(selected_layer, features, wave_input)
        
        # 5. 元认知评估 (L3 始终参与)
        meta_evaluation = self._meta_cognitive_eval(
            layer_result, selected_layer, features
        )
        
        # 6. 量子增强 (如果启用)
        quantum_result = {}
        if self.config.enable_quantum:
            quantum_result = self._quantum_enhance(
                wave_input, layer_result, meta_evaluation
            )
        
        # 7. 更新状态
        elapsed_ms = (time.time() - start_time) * 1000
        self._update_state(selected_layer, elapsed_ms)
        
        return {
            'selected_layer': selected_layer,
            'layer_name': COGNITIVE_LAYERS[selected_layer],
            'layer_weights': layer_weights.tolist(),
            'layer_result': layer_result,
            'meta_evaluation': meta_evaluation,
            'quantum_result': quantum_result,
            'routing_time_ms': elapsed_ms,
        }
    
    def _extract_features(self, wave: ComplexWaveTensor) -> torch.Tensor:
        """提取认知特征"""
        amp_flat = wave.amplitude.flatten()
        phase_flat = wave.phase.flatten()
        
        # 统计特征
        stats = torch.tensor([
            amp_flat.mean(), amp_flat.std(), amp_flat.max(), amp_flat.min(),
            phase_flat.mean(), phase_flat.std(),
            (amp_flat > amp_flat.mean()).float().mean(),
            torch.abs(amp_flat - amp_flat.mean()).mean()
        ], dtype=torch.float32)
        
        # 拼接特征
        base = torch.cat([amp_flat, phase_flat])
        if base.shape[0] < 248:  # 256 - 8 stats
            base = torch.cat([base, torch.zeros(248 - base.shape[0])])
        elif base.shape[0] > 248:
            base = base[:248]
        
        return torch.cat([stats, base])
    
    def _adaptive_layer_selection(self, layer_weights: torch.Tensor,
                                  context: Optional[Dict]) -> int:
        """自适应层选择"""
        if context is None:
            return torch.argmax(layer_weights).item()
        
        # 根据任务难度调整
        difficulty = context.get('difficulty', 0.5)
        time_budget = context.get('time_budget_ms', float('inf'))
        
        # 高难度任务倾向 L2/L3
        if difficulty > 0.7:
            if layer_weights[1] > layer_weights[2]:
                return 1
            else:
                return 2
        # 低延迟要求倾向 L1
        elif time_budget < 50:
            return 0
        else:
            return torch.argmax(layer_weights).item()
    
    def _route_to_layer(self, layer_idx: int, 
                       features: torch.Tensor,
                       wave: ComplexWaveTensor) -> Dict:
        """路由到指定认知层"""
        gate = self.layer_gates[layer_idx]
        expert_weights = torch.softmax(gate(features), dim=-1)
        
        # Top-2 专家
        top_k_values, top_k_indices = torch.topk(expert_weights, k=2)
        
        # 获取专家信息
        experts = self.layer_experts[layer_idx]
        
        # 执行专家计算 (简化版)
        expert_outputs = []
        for idx, weight in zip(top_k_indices, top_k_values):
            expert_idx = int(idx)
            expert_info = experts[expert_idx]
            expert_output = self._execute_expert(
                layer_idx, expert_idx, wave, weight.item()
            )
            expert_outputs.append({
                'expert': expert_info,
                'weight': weight.item(),
                'output': expert_output
            })
        
        return {
            'layer': layer_idx,
            'expert_weights': expert_weights.tolist(),
            'top_experts': top_k_indices.tolist(),
            'expert_outputs': expert_outputs,
        }
    
    def _execute_expert(self, layer: int, expert_idx: int,
                       wave: ComplexWaveTensor, weight: float) -> ComplexWaveTensor:
        """执行专家计算"""
        if layer == 0:
            # L1: 快速模式匹配
            return ComplexWaveTensor(
                amplitude=wave.amplitude * weight * 2.0,  # 放大快速响应
                phase=wave.phase
            )
        elif layer == 1:
            # L2: 逻辑推理
            reasoned_amp = wave.amplitude * (1.0 + weight * 0.5)
            reasoned_phase = wave.phase + weight * 0.3
            return ComplexWaveTensor(
                amplitude=reasoned_amp,
                phase=reasoned_phase
            )
        else:
            # L3: 元认知
            meta_amp = wave.amplitude.mean() * torch.ones_like(wave.amplitude)
            meta_phase = wave.phase + weight * 0.1
            return ComplexWaveTensor(
                amplitude=meta_amp,
                phase=meta_phase
            )
    
    def _meta_cognitive_eval(self, layer_result: Dict,
                            selected_layer: int,
                            features: torch.Tensor) -> Dict:
        """元认知评估"""
        confidence = layer_result.get('expert_weights', [0])
        max_confidence = max(confidence) if confidence else 0
        
        # 评估当前层是否合适
        layer_appropriateness = 1.0 - abs(selected_layer - features[:3].mean().item())
        
        # 建议层调整
        suggested_layer = selected_layer
        if max_confidence < 0.3:
            # 低置信度，建议升级到更高层
            suggested_layer = min(selected_layer + 1, 2)
        
        return {
            'confidence': max_confidence,
            'layer_appropriateness': layer_appropriateness,
            'suggested_layer': suggested_layer,
            'needs_adjustment': suggested_layer != selected_layer,
        }
    
    def _quantum_enhance(self, wave: ComplexWaveTensor,
                        layer_result: Dict,
                        meta_eval: Dict) -> Dict:
        """量子增强"""
        result = {'enhanced': False}
        
        if 'tda' in self.quantum_components:
            tda_features = self.quantum_components['tda'].extract(wave)
            result['tda_features'] = tda_features.tolist()
            result['enhanced'] = True
        
        if 'physics' in self.quantum_components:
            physics_result = self.quantum_components['physics'].route(wave)
            result['physics_top_domain'] = physics_result['top_domains']
            result['enhanced'] = True
        
        return result
    
    def _update_state(self, selected_layer: int, elapsed_ms: float):
        """更新路由状态"""
        self.state.total_routings += 1
        self.state.current_layer = selected_layer
        
        layer_name = COGNITIVE_LAYERS[selected_layer]
        if layer_name not in self.state.layer_stats:
            self.state.layer_stats[layer_name] = {
                'count': 0, 'total_time_ms': 0, 'avg_time_ms': 0
            }
        
        stats = self.state.layer_stats[layer_name]
        stats['count'] += 1
        stats['total_time_ms'] += elapsed_ms
        stats['avg_time_ms'] = stats['total_time_ms'] / stats['count']
    
    def get_layer_stats(self) -> Dict:
        """获取各层统计信息"""
        return self.state.layer_stats


def create_three_layer_router(config: Optional[ThreeLayerConfig] = None) -> ThreeLayerCognitiveRouter:
    """工厂函数: 创建三层认知路由器"""
    return ThreeLayerCognitiveRouter(config)
