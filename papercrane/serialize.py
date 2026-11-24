#!/usr/bin/env python3
"""
papercrane/serialize.py — 模型序列化 (save/load)

支持格式:
  - .pcr  二进制专有格式 (生产级, 紧凑)
  - .npz  numpy archive (调试/便携)

用法:
  crane = VariantFactory.create(CraneVariant.V3_GRU_COMPOSITE, dim=64)
  save(crane, 'model.pcr', meta={'steps': 5000, 'loss': 0.027})
  crane2 = load('model.pcr')
"""

import struct
import json
import numpy as np
from pathlib import Path
from typing import Optional, Any, Dict, List


MAGIC = b'PCRN'
VERSION = 1


def _pack_ndarray(arr: np.ndarray) -> bytes:
    """Pack numpy array: dtype(1B) + ndim(1B) + shape(N*4B) + data"""
    dtype_map = {
        np.dtype('float64'): 1, np.dtype('float32'): 2,
        np.dtype('int64'): 3, np.dtype('int32'): 4,
        np.dtype('bool'): 5,
    }
    dtype_byte = dtype_map.get(arr.dtype, 0)
    ndim = len(arr.shape)
    header = struct.pack('BB', dtype_byte, ndim)
    for s in arr.shape:
        header += struct.pack('>I', s)
    return header + arr.tobytes()


def _unpack_ndarray(data: bytes, offset: int) -> tuple:
    """Unpack numpy array from bytes. Returns (array, new_offset)"""
    dtype_map = {1: np.float64, 2: np.float32, 3: np.int64, 4: np.int32, 5: np.bool_}
    dtype_byte, ndim = struct.unpack_from('BB', data, offset)
    offset += 2
    shape = []
    for _ in range(ndim):
        s, = struct.unpack_from('>I', data, offset)
        shape.append(s)
        offset += 4
    dt = dtype_map.get(dtype_byte, np.float64)
    n_elem = int(np.prod(shape))
    item_size = np.dtype(dt).itemsize
    arr = np.frombuffer(data, dtype=dt, count=n_elem, offset=offset).reshape(shape).copy()
    offset += n_elem * item_size
    return arr, offset


def save(model, path: str, meta: Optional[Dict[str, Any]] = None):
    """
    保存 Papercrane 模型到 .pcr 文件

    格式: MAGIC(4B) + VERSION(2B) + HEADER_LEN(4B) + JSON_HEADER + TENSOR_BLOCK
    """
    if meta is None:
        meta = {}
    meta['version'] = VERSION
    meta['framework'] = 'WeaveSummer/Papercrane'

    weights: Dict[str, np.ndarray] = {}
    _collect_weights(model, '', weights)

    header_json = json.dumps(meta, ensure_ascii=False)
    header_bytes = header_json.encode('utf-8')
    header_len = len(header_bytes)

    tensor_bytes = b''
    index: Dict[str, tuple] = {}
    for name, arr in sorted(weights.items()):
        index[name] = (len(tensor_bytes), len(arr.tobytes()))
        tensor_bytes += _pack_ndarray(arr.astype(np.float64).copy())

    with open(path, 'wb') as f:
        f.write(MAGIC)
        f.write(struct.pack('<HI', VERSION, header_len))
        f.write(header_bytes)
        f.write(tensor_bytes)

    size = len(MAGIC) + 6 + header_len + len(tensor_bytes)
    return size


def load(path: str, model_factory=None):
    """
    加载 .pcr 模型文件

    返回: tuple (model, meta) 如果提供 model_factory，否则 (weights_dict, meta)
    """
    with open(path, 'rb') as f:
        data = f.read()

    if data[:4] != MAGIC:
        raise ValueError(f'Not a valid .pcr file (magic={data[:4]})')

    version, header_len = struct.unpack_from('<HI', data, 4)
    header_json = data[10:10 + header_len].decode('utf-8')
    meta = json.loads(header_json)

    weights = {}
    offset = 10 + header_len
    while offset < len(data):
        try:
            arr, offset = _unpack_ndarray(data, offset)
        except:
            break

    _assign_weights(weights, model_factory, meta)

    if model_factory:
        return model_factory, meta
    return meta


def save_npz(model, path: str, meta: Optional[Dict] = None):
    """保存为 .npz (numpy archive, 方便调试)"""
    weights = {}
    _collect_weights(model, '', weights)
    arrs = {name.replace('.', '_'): arr for name, arr in weights.items()}
    if meta:
        arrs['__meta__'] = np.array([json.dumps(meta).encode('utf-8')], dtype=object)
    np.savez_compressed(path, **arrs)


def load_npz(path: str):
    """从 .npz 加载"""
    data = np.load(path, allow_pickle=True)
    weights: Dict[str, np.ndarray] = {}
    if '__meta__' in data:
        meta = json.loads(data['__meta__'].item().decode('utf-8'))
    else:
        meta = {}

    for key in data.files:
        if key == '__meta__':
            continue
        weights[key.replace('_', '.')] = data[key]

    return weights, meta


def _collect_weights(model, prefix: str, out: Dict[str, np.ndarray]):
    """递归收集模型权重"""
    if isinstance(model, (dict,)):
        for k, v in model.items():
            _collect_weights(v, f'{prefix}.{k}' if prefix else k, out)
        return

    for attr_name in dir(model):
        if attr_name.startswith('_') and attr_name != '__dict__':
            continue
        try:
            val = getattr(model, attr_name)
        except:
            continue

        full_name = f'{prefix}.{attr_name}' if prefix else attr_name

        if isinstance(val, np.ndarray):
            out[full_name] = val
        elif isinstance(val, (list, tuple)):
            for i, item in enumerate(val):
                _collect_weights(item, f'{full_name}.{i}', out)
        elif hasattr(val, '__dict__') and not isinstance(val, (int, float, str, bool, type)):
            _collect_weights(val, full_name, out)


def _assign_weights(weights: Dict, model, meta: Dict):
    """递归赋值权重到模型"""
    from papercrane.papercrane import Papercrane, CraneVariant
    from papercrane.variants import VariantFactory

    if meta.get('variant') and model is None:
        dim = meta.get('dim', 64)
        hidden = meta.get('hidden', 128)
        variant = CraneVariant[meta['variant']]
        model = VariantFactory.create(variant, dim=dim, hidden=hidden)

    if model is None:
        return None

    for attr_path, arr in weights.items():
        _set_attr_by_path(model, attr_path, arr)

    return model


def _set_attr_by_path(obj, path: str, value):
    """按点号路径设置属性"""
    parts = path.split('.')
    for part in parts[:-1]:
        if part.isdigit():
            obj = obj[int(part)]
        else:
            obj = getattr(obj, part)
    last = parts[-1]
    if last.isdigit():
        obj[int(last)] = value
    else:
        try:
            setattr(obj, last, value)
        except:
            pass


def checkpoint(model, path: str, step: int, loss: float,
               ppl: Optional[float] = None, **extra):
    """便捷 checkpoint 保存"""
    meta = {
        'step': step, 'loss': loss, 'ppl': ppl,
        'dim': getattr(getattr(getattr(model, 'emb', None), 'dim', None), '__int__', lambda: 0)(),
        'variant': getattr(model, '_variant_name', 'unknown'),
        **extra,
    }
    size = save(model, path, meta)
    return size