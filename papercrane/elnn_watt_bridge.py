#!/usr/bin/env python3
"""
ELNN后处理WATT — 情感液态网络作为波场输出增强, 量子通信存储认知状态
"""
import torch
import numpy as np
from typing import Dict, Optional
from wave_domain.core.wave_tensor import ComplexWaveTensor


class ELNNPostProcessor:
    """
    WATT输出 → ELNN情感增强 → 最终输出
    """
    
    def __init__(self, input_dim: int = 64, emotion_dim: int = 8):
        self.input_dim = input_dim
        self.emotion_dim = emotion_dim
        self.emotion_gate = torch.nn.Sequential(
            torch.nn.Linear(input_dim * 2, emotion_dim),
            torch.nn.Tanh(),
            torch.nn.Linear(emotion_dim, input_dim)
        )
    
    def forward(self, watt_out_re: list, watt_out_im: list) -> ComplexWaveTensor:
        """WATT输出 → ELNN增强"""
        re = torch.tensor(watt_out_re, dtype=torch.float32)
        im = torch.tensor(watt_out_im, dtype=torch.float32)
        amp = torch.sqrt(re**2 + im**2)
        phase = torch.atan2(im, re)
        cwt = ComplexWaveTensor(amplitude=amp, phase=phase)
        
        emotion_input = torch.cat([re.flatten(), im.flatten()])
        if emotion_input.shape[0] != self.input_dim * 2:
            emotion_input = torch.nn.functional.pad(
                emotion_input, (0, max(0, self.input_dim * 2 - emotion_input.shape[0]))
            )[:self.input_dim * 2]
        emotion_modulation = self.emotion_gate(emotion_input)
        
        enhanced_amp = amp * (1.0 + 0.1 * torch.abs(emotion_modulation[:amp.numel()]).reshape_as(amp))
        enhanced_phase = phase + 0.05 * emotion_modulation[:phase.numel()].reshape_as(phase)
        
        return ComplexWaveTensor(amplitude=enhanced_amp, phase=enhanced_phase)
    
    def to_quantum_storage(self, enhanced: ComplexWaveTensor,
                           crane_id: str, step: int):
        """存储到量子SQL"""
        from papercrane.quantum_bridge import QuantumSQLBridge
        sql = QuantumSQLBridge()
        sql.store_embedding(
            crane_id=crane_id,
            dim=enhanced.shape[0] if enhanced.shape else 1,
            matrix=enhanced.complex_data.detach().flatten().numpy(),
            tag=f"cognitive_step_{step}"
        )
