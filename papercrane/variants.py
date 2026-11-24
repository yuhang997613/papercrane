#!/usr/bin/env python3
"""
Papercrane Variants — 变体工厂 (统一所有 crane 版本创建)

使用方法:
  factory = VariantFactory()
  v1_crane = factory.create(CraneVariant.V1_QWT_WATT, dim=256)
  v3_crane = factory.create(CraneVariant.V3_GRU_COMPOSITE, dim=64, hidden=128)
  word_crane = factory.create(CraneVariant.WORD_SSM_MANIFOLD, dim=64)
"""

from typing import List, Optional
from .config import PapercraneConfig, CraneVariant
from .papercrane import Papercrane


class VariantFactory:
    @staticmethod
    def create(variant: CraneVariant = CraneVariant.V3_GRU_COMPOSITE,
               **overrides) -> Papercrane:
        base = PapercraneConfig()
        base.variant = variant

        if variant == CraneVariant.V1_QWT_WATT:
            base.dim = overrides.get('dim', 256)
            base.n_layers = overrides.get('n_layers', 4)
            base.n_experts = overrides.get('n_experts', 8)
        elif variant == CraneVariant.V2_SSM_GRAD:
            base.dim = overrides.get('dim', 64)
            base.n_layers = overrides.get('n_layers', 2)
            base.lr = overrides.get('lr', 3e-4)
        elif variant == CraneVariant.V3_GRU_COMPOSITE:
            base.dim = overrides.get('dim', 64)
            base.hidden = overrides.get('hidden', 128)
            base.n_layers = overrides.get('n_layers', 1)
            base.lr = overrides.get('lr', 5e-4)
            base.wd = overrides.get('wd', 1e-4)
        elif variant == CraneVariant.WORD_SSM_MANIFOLD:
            base.dim = overrides.get('dim', 64)
            base.n_layers = overrides.get('n_layers', 2)
            base.lr = overrides.get('lr', 3e-4)
        elif variant == CraneVariant.PROPER_ADAMW:
            base.dim = overrides.get('dim', 128)
            base.n_layers = overrides.get('n_layers', 4)
            base.lr = overrides.get('lr', 5e-4)
        elif variant == CraneVariant.TRAIN_CONTRASTIVE:
            base.dim = overrides.get('dim', 128)
            base.n_layers = overrides.get('n_layers', 2)
            base.lr = overrides.get('lr', 1e-3)
            base.contrast_weight = 0.3
        elif variant == CraneVariant.FINAL_CHAR:
            base.dim = overrides.get('dim', 32)
            base.n_layers = overrides.get('n_layers', 1)
            base.lr = overrides.get('lr', 1e-2)

        for k, v in overrides.items():
            if hasattr(base, k):
                setattr(base, k, v)

        return Papercrane(config=base)

    @staticmethod
    def create_fleet(count: int, variant: CraneVariant = CraneVariant.V3_GRU_COMPOSITE,
                     group: str = "fleet", **overrides) -> List[Papercrane]:
        """创建一组纸鹤 (舰队)"""
        fleet = []
        for i in range(count):
            crane = VariantFactory.create(variant, **overrides)
            crane.id = f"{group}_{i}"
            crane.cfg.agent_group = group
            fleet.append(crane)
        return fleet

    @staticmethod
    def create_edge_variants(base_variant: CraneVariant = CraneVariant.PROPER_ADAMW,
                             base_dim: int = 128) -> List[Papercrane]:
        """创建端侧变体: 不同精度/规模的纸鹤"""
        variants = []
        for dim, prec, name in [(32, 8, "nano"), (64, 16, "micro"),
                                 (128, 32, "mini"), (256, 32, "standard")]:
            cfg = PapercraneConfig()
            cfg.variant = base_variant
            cfg.dim = dim
            cfg.precision = prec
            cfg.pcu_count = max(1, dim // 64)
            cfg.agent_id = name
            variants.append(Papercrane(config=cfg))
        return variants