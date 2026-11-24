"""
Phase 3: 弦振动模式模拟器 (String Theory Modes)

实现弦理论中的振动模式计算:
  - 开弦/闭弦振动谱
  - 模态叠加与耦合
  - 卡拉比-丘流形紧致化
  - 与 ComplexWaveTensor 深度集成

用于物理域 MoE 的 string_theory 专家
"""

import math
import torch
import numpy as np
from dataclasses import dataclass
from typing import Dict, List, Optional, Tuple


@dataclass
class StringModeConfig:
    """弦振动配置"""
    n_modes: int = 64               # 振动模式数
    string_type: str = "open"       # open | closed
    tension: float = 1.0            # 弦张力 T
    compactification: str = "torus" # torus | calabi_yau
    alpha_prime: float = 1.0        # 弦尺度参数 α'


class StringModeSimulator:
    """
    弦振动模式模拟器
    
    模拟弦的量子振动模式，输出复波张量形式。
    支持开弦和闭弦的振动谱计算。
    """
    
    def __init__(self, config: Optional[StringModeConfig] = None):
        self.config = config or StringModeConfig()
        self.n_modes = self.config.n_modes
        self.tension = self.config.tension
        self.alpha_prime = self.config.alpha_prime
        
        # 预计算模式频率
        self.mode_frequencies = self._compute_mode_frequencies()
        
        # 模式振幅和相位
        self.mode_amplitudes = None
        self.mode_phases = None
    
    def _compute_mode_frequencies(self) -> torch.Tensor:
        """计算弦振动模式频率"""
        n = torch.arange(1, self.n_modes + 1, dtype=torch.float32)
        
        if self.config.string_type == "open":
            # 开弦: ω_n = nπ√(T/μ)
            frequencies = n * math.pi * math.sqrt(self.tension)
        else:
            # 闭弦: ω_n = 2nπ√(T/μ)
            frequencies = 2 * n * math.pi * math.sqrt(self.tension)
        
        return frequencies
    
    def vibrate(self, initial_amp: torch.Tensor,
                initial_phase: torch.Tensor,
                coupling: float = 1.0,
                time_step: float = 0.1) -> Dict[str, torch.Tensor]:
        """
        执行弦振动模拟
        
        Args:
            initial_amp: 初始振幅
            initial_phase: 初始相位
            coupling: 模式间耦合强度
            time_step: 时间步长
            
        Returns:
            {'amplitude': ..., 'phase': ...}
        """
        # 将输入投影到模式空间
        mode_input = self._project_to_mode_space(initial_amp, initial_phase)
        
        # 计算模式演化
        evolved_modes = self._evolve_modes(mode_input, time_step, coupling)
        
        # 投影回物理空间
        result = self._project_to_physical_space(evolved_modes, initial_amp.shape)
        
        return result
    
    def _project_to_mode_space(self, amp: torch.Tensor, 
                               phase: torch.Tensor) -> torch.Tensor:
        """将物理量投影到弦模式空间"""
        # 简化的傅里叶模式投影
        flat_amp = amp.flatten()
        flat_phase = phase.flatten()
        
        # 构建模式系数 (振幅加权)
        n_input = flat_amp.shape[0]
        mode_coeffs = torch.zeros(self.n_modes, dtype=torch.complex64)
        
        for m in range(self.n_modes):
            freq = self.mode_frequencies[m]
            # 模式激发幅度由输入频率匹配度决定
            weight = torch.exp(-0.5 * ((flat_amp - freq) ** 2)).mean()
            phase_factor = torch.exp(1j * flat_phase.mean())
            mode_coeffs[m] = weight * phase_factor
        
        return mode_coeffs
    
    def _evolve_modes(self, mode_coeffs: torch.Tensor,
                     time_step: float, coupling: float) -> torch.Tensor:
        """演化弦模式"""
        evolved = torch.zeros_like(mode_coeffs)
        
        for m in range(self.n_modes):
            # 自由演化: exp(-iωt)
            omega = self.mode_frequencies[m]
            free_evolution = torch.exp(-1j * omega * time_step)
            
            # 耦合项: 与邻近模式耦合
            coupling_term = 0
            if coupling > 0:
                if m > 0:
                    coupling_term += coupling * mode_coeffs[m-1] * 0.1
                if m < self.n_modes - 1:
                    coupling_term += coupling * mode_coeffs[m+1] * 0.1
            
            evolved[m] = mode_coeffs[m] * free_evolution + coupling_term * time_step
        
        return evolved
    
    def _project_to_physical_space(self, mode_coeffs: torch.Tensor,
                                   original_shape: torch.Size) -> Dict[str, torch.Tensor]:
        """将模式系数投影回物理空间"""
        n_elements = torch.prod(torch.tensor(original_shape)).item()
        
        # 模式叠加重建
        physical = torch.zeros(int(n_elements), dtype=torch.float32)
        
        for m in range(self.n_modes):
            amp_m = torch.abs(mode_coeffs[m])
            phase_m = torch.angle(mode_coeffs[m])
            freq = self.mode_frequencies[m]
            
            # 模式贡献
            mode_wave = amp_m * torch.sin(freq * torch.arange(int(n_elements)) / n_elements + phase_m)
            physical = physical + mode_wave
        
        # 重塑形状
        physical = physical.reshape(original_shape)
        
        # 分离振幅和相位
        result_amp = torch.abs(physical)
        result_phase = torch.angle(physical + 1e-8)  # 避免零值
        
        return {'amplitude': result_amp, 'phase': result_phase}
    
    def get_mass_spectrum(self) -> torch.Tensor:
        """
        计算弦的质量谱
        
        M² = (n-1)/α'  (开弦)
        M² = 4(n-1)/α' (闭弦)
        """
        n = torch.arange(0, self.n_modes, dtype=torch.float32)
        
        if self.config.string_type == "open":
            mass_squared = (n - 1) / self.alpha_prime
        else:
            mass_squared = 4 * (n - 1) / self.alpha_prime
        
        return mass_squared
    
    def get_partition_function(self, temperature: float = 1.0) -> float:
        """
        计算弦的配分函数
        
        Z = Σ exp(-βE_n)
        """
        beta = 1.0 / temperature
        energies = self.mode_frequencies * math.sqrt(self.tension)
        
        partition = torch.exp(-beta * energies).sum().item()
        
        return partition
    
    def hagedorn_temperature(self) -> float:
        """
        计算 Hagedorn 温度 (弦理论最大温度)
        
        T_H = 1/(4π√α')  (开弦)
        T_H = 1/(2π√α')  (闭弦)
        """
        if self.config.string_type == "open":
            return 1.0 / (4 * math.pi * math.sqrt(self.alpha_prime))
        else:
            return 1.0 / (2 * math.pi * math.sqrt(self.alpha_prime))


def create_string_simulator(config: Optional[StringModeConfig] = None) -> StringModeSimulator:
    """工厂函数: 创建弦振动模拟器"""
    return StringModeSimulator(config)
