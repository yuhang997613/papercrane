"""
Phase 3: 物理计算域 MoE 路由器

物理计算域专家映射:
  - mechanics: 经典力学模拟 (刚体、弹性体)
  - fluid: 流体力学 (Navier-Stokes 近似)
  - electromagnetism: 电磁场计算
  - thermodynamics: 热力学过程
  - quantum_physics: 量子力学模拟
  - string_theory: 弦振动模式
  - relativity: 相对论效应
  - statistical: 统计物理/系综

与 ComplexWaveTensor 深度集成:
  - 输入: ComplexWaveTensor (来自 unified_tensor.py)
  - 输出: ComplexWaveTensor + 物理量解释
  - TDA 特征增强 (来自 tda_quantum_bridge.py)
"""

import math
import torch
import numpy as np
from dataclasses import dataclass, field
from typing import Dict, List, Optional, Tuple

from wave_domain.core.wave_tensor import ComplexWaveTensor
from wave_domain.core.unified_tensor import TensorBridge


# 物理计算域映射
PHYSICS_DOMAINS = {
    0: "mechanics",           # 经典力学
    1: "fluid",               # 流体力学
    2: "electromagnetism",    # 电磁场
    3: "thermodynamics",      # 热力学
    4: "quantum_physics",     # 量子力学
    5: "string_theory",       # 弦理论
    6: "relativity",          # 相对论
    7: "statistical",         # 统计物理
}


@dataclass
class PhysicsExpertState:
    """物理专家运行时状态"""
    domain: str
    energy_conservation: float = 1.0  # 能量守恒比率 (0-1)
    simulation_error: float = 0.0     # 模拟误差
    timesteps: int = 0
    entangled: bool = False           # 是否与量子模块纠缠


@dataclass 
class PhysicsMoEConfig:
    """物理域 MoE 配置"""
    n_experts: int = 8
    expert_dim: int = 256
    tda_enabled: bool = True          # TDA 特征增强开关
    n_string_modes: int = 64          # 弦振动模式数
    quantum_coupling: bool = True     # 量子耦合开关
    integration_method: str = "rk4"   # rk4 | euler | symplectic


class PhysicsDomainMoERouter:
    """
    物理计算域 MoE 路由器
    
    根据输入波张量特征，路由到最合适的物理专家进行计算。
    支持 TDA 拓扑特征增强和量子耦合。
    """
    
    def __init__(self, config: Optional[PhysicsMoEConfig] = None):
        self.config = config or PhysicsMoEConfig()
        self.n_experts = self.config.n_experts
        
        # Gate 网络: 从波张量特征 -> 专家权重
        self.gate = torch.nn.Sequential(
            torch.nn.Linear(512, 256),
            torch.nn.ReLU(),
            torch.nn.Linear(256, self.n_experts)
        )
        
        # 专家物理状态
        self.expert_states = {}
        for idx, domain in PHYSICS_DOMAINS.items():
            self.expert_states[idx] = PhysicsExpertState(domain=domain)
        
        # TDA 特征提取器 (Phase 3 组件)
        self.tda_extractor = None
        if self.config.tda_enabled:
            from papercrane.tda_quantum_bridge import TDAFeatureExtractor
            self.tda_extractor = TDAFeatureExtractor()
        
        # 弦振动模拟器
        self.string_simulator = None
        if "string_theory" in PHYSICS_DOMAINS.values():
            from papercrane.string_modes import StringModeSimulator, StringModeConfig
            self.string_simulator = StringModeSimulator(
                StringModeConfig(n_modes=self.config.n_string_modes)
            )
        
        # 专家计算图 (物理模拟算子)
        self._build_expert_operators()
    
    def _build_expert_operators(self):
        """构建各物理专家的计算算子"""
        self.expert_operators = {
            0: self._op_mechanics,
            1: self._op_fluid,
            2: self._op_electromagnetism,
            3: self._op_thermodynamics,
            4: self._op_quantum_physics,
            5: self._op_string_theory,
            6: self._op_relativity,
            7: self._op_statistical,
        }
    
    def route(self, wave_input: ComplexWaveTensor, 
              physics_context: Optional[Dict] = None) -> Dict:
        """
        路由物理计算域
        
        Args:
            wave_input: 输入的复波张量
            physics_context: 物理上下文 (重力场、温度等)
            
        Returns:
            路由结果 + 物理专家计算输出
        """
        # 1. 提取特征 (振幅 + 相位 + 可选 TDA 特征)
        features = self._extract_features(wave_input)
        
        # 2. Gate 计算专家权重
        expert_weights = torch.softmax(self.gate(features), dim=-1)
        
        # 3. Top-K 专家选择
        top_k_values, top_k_indices = torch.topk(expert_weights, k=2)
        top_experts = top_k_indices.tolist()
        top_domains = [PHYSICS_DOMAINS[int(i)] for i in top_k_indices]
        
        # 4. 执行选中专家计算
        expert_outputs = {}
        combined_result = torch.zeros_like(wave_input.amplitude)
        
        for idx, weight in zip(top_k_indices, top_k_values):
            expert_idx = int(idx)
            op = self.expert_operators[expert_idx]
            output = op(wave_input, weight.item(), physics_context)
            expert_outputs[expert_idx] = output
            combined_result = combined_result + weight.item() * output.amplitude
        
        # 5. 更新专家状态
        for idx in top_k_indices:
            expert_idx = int(idx)
            self.expert_states[expert_idx].timesteps += 1
        
        # 6. 构建输出复波张量
        result_tensor = ComplexWaveTensor(
            amplitude=combined_result,
            phase=wave_input.phase.clone()
        )
        
        return {
            'expert_weights': expert_weights.tolist(),
            'top_experts': top_experts,
            'top_domains': top_domains,
            'confidence': top_k_values.sum().item(),
            'result_tensor': result_tensor,
            'expert_outputs': expert_outputs,
        }
    
    def _extract_features(self, wave: ComplexWaveTensor) -> torch.Tensor:
        """提取波张量特征，可选 TDA 增强"""
        amp_flat = wave.amplitude.flatten()
        phase_flat = wave.phase.flatten()
        
        # 基础特征
        base_features = torch.cat([amp_flat, phase_flat])
        
        # 补齐到 512 维
        if base_features.shape[0] < 512:
            padding = torch.zeros(512 - base_features.shape[0])
            base_features = torch.cat([base_features, padding])
        elif base_features.shape[0] > 512:
            base_features = base_features[:512]
        
        # TDA 特征增强
        if self.tda_extractor is not None:
            tda_features = self.tda_extractor.extract(wave)
            # 融合 TDA 特征
            tda_flat = tda_features.flatten()[:128]
            if tda_flat.shape[0] < 128:
                tda_flat = torch.cat([tda_flat, torch.zeros(128 - tda_flat.shape[0])])
            base_features[:128] = 0.7 * base_features[:128] + 0.3 * tda_flat
        
        return base_features
    
    # ---- 各物理专家算子 ----
    
    def _op_mechanics(self, wave: ComplexWaveTensor, 
                     weight: float, context: Optional[Dict]) -> ComplexWaveTensor:
        """经典力学: 牛顿运动方程近似"""
        # 振幅 -> 位移, 相位 -> 动量
        displacement = wave.amplitude * weight
        momentum = wave.phase * weight * 0.5
        return ComplexWaveTensor(amplitude=displacement, phase=momentum)
    
    def _op_fluid(self, wave: ComplexWaveTensor,
                 weight: float, context: Optional[Dict]) -> ComplexWaveTensor:
        """流体力学: 简化 Navier-Stokes"""
        # 涡度近似 (取绝对值保证振幅非负)
        vorticity = torch.abs(wave.amplitude * torch.sin(wave.phase)) * weight
        pressure = wave.amplitude ** 2 * weight * 0.3
        return ComplexWaveTensor(amplitude=vorticity, phase=pressure)
    
    def _op_electromagnetism(self, wave: ComplexWaveTensor,
                            weight: float, context: Optional[Dict]) -> ComplexWaveTensor:
        """电磁场: 麦克斯韦方程近似"""
        # E 场和 B 场耦合
        e_field = wave.amplitude * weight
        b_field = wave.phase * weight * 0.7
        return ComplexWaveTensor(amplitude=e_field, phase=b_field)
    
    def _op_thermodynamics(self, wave: ComplexWaveTensor,
                          weight: float, context: Optional[Dict]) -> ComplexWaveTensor:
        """热力学: 熵增过程"""
        entropy = -wave.amplitude * torch.log(wave.amplitude + 1e-8) * weight
        temperature = wave.amplitude.mean() * torch.ones_like(wave.phase) * weight
        return ComplexWaveTensor(amplitude=entropy, phase=temperature)
    
    def _op_quantum_physics(self, wave: ComplexWaveTensor,
                           weight: float, context: Optional[Dict]) -> ComplexWaveTensor:
        """量子力学: 薛定谔方程演化"""
        # 波函数演化近似
        psi = wave.amplitude * torch.exp(1j * wave.phase)
        evolved = psi * torch.exp(torch.tensor(-1j * weight * 0.1))
        return ComplexWaveTensor(
            amplitude=torch.abs(evolved),
            phase=torch.angle(evolved)
        )
    
    def _op_string_theory(self, wave: ComplexWaveTensor,
                         weight: float, context: Optional[Dict]) -> ComplexWaveTensor:
        """弦理论: 弦振动模式"""
        if self.string_simulator is None:
            return ComplexWaveTensor(
                amplitude=wave.amplitude * weight,
                phase=wave.phase * weight
            )
        
        modes = self.string_simulator.vibrate(
            initial_amp=wave.amplitude,
            initial_phase=wave.phase,
            coupling=weight
        )
        return ComplexWaveTensor(
            amplitude=modes['amplitude'],
            phase=modes['phase']
        )
    
    def _op_relativity(self, wave: ComplexWaveTensor,
                      weight: float, context: Optional[Dict]) -> ComplexWaveTensor:
        """相对论: 时空弯曲效应"""
        gamma = 1.0 / math.sqrt(1 - weight ** 2 + 1e-8)
        dilated_amp = wave.amplitude * gamma
        contracted_phase = wave.phase / gamma
        return ComplexWaveTensor(amplitude=dilated_amp, phase=contracted_phase)
    
    def _op_statistical(self, wave: ComplexWaveTensor,
                       weight: float, context: Optional[Dict]) -> ComplexWaveTensor:
        """统计物理: 系综平均"""
        mean_amp = wave.amplitude.mean()
        std_amp = wave.amplitude.std()
        distribution = torch.normal(mean_amp, std_amp, size=wave.amplitude.shape) * weight
        return ComplexWaveTensor(amplitude=torch.abs(distribution), phase=wave.phase)


def create_physics_moe(config: Optional[PhysicsMoEConfig] = None) -> PhysicsDomainMoERouter:
    """工厂函数: 创建物理域 MoE 路由器"""
    return PhysicsDomainMoERouter(config)
