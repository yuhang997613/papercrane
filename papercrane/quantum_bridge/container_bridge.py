#!/usr/bin/env python3
"""
ContainerBridge — 量子容器桥接层 (真实 OS 进程集成)

将 WeaveSummer 的编排/部署映射为 QuantumContainer + 真实 OS 进程:
  - CraneOrchestrator.pipeline() → QuantumContainer 微服务链 + OS PCB
  - EdgeDeployer.deploy()        → QuantumContainer 快照 + 进程快照
  - 多纸鹤协作                   → 量子纠缠网络 + IPC 通道
  - 真实进程管理: 通过 ProcessManager 创建/管理 PCB

核心改进:
  - create_crane_container() 现在创建真实 OS 进程 (PCB)
  - 量子容器状态与 OS 进程状态同步
  - 支持进程级别的生命周期管理 (start/stop/restart)
"""
import numpy as np
import time
from typing import Dict, List, Optional, Any, Tuple
from datetime import datetime
import subprocess
import os
import signal

# Import the formal quantum_comm package (quantum_base-backed)
import sys
from pathlib import Path
_repo_root = Path(__file__).resolve().parent.parent.parent
if str(_repo_root) not in sys.path:
    sys.path.insert(0, str(_repo_root))
from quantum_comm import QuantumContainer

# OS 进程管理集成
try:
    _os_dir = Path(__file__).parent.parent.parent / "weave_summer_os"
    if str(_os_dir) not in sys.path:
        sys.path.insert(0, str(_os_dir))
    from kernel.process import ProcessManager, ProcessState
    _OS_AVAILABLE = True
except Exception:
    _OS_AVAILABLE = False


class ContainerBridge:
    """
    桥接 WeaveSummer ↔ QuantumContainer + 真实 OS 进程
    
    提供:
    - 创建纸鹤容器 (多纸鹤作为纠缠微服务 + 真实 OS 进程)
    - 容器快照管理 + 进程快照
    - 从快照恢复纸鹤集群 + 进程恢复
    - 获取容器量子信息 (纠缠熵等)
    - 进程级别生命周期管理 (start/stop/restart/kill)
    """
    
    def __init__(self, container_id: str = "quantum_app_1",
                 image: str = "quantum:latest",
                 n_qubits: int = 4,
                 pm: Optional['ProcessManager'] = None):
        self.container = QuantumContainer(
            container_id=container_id, image=image
        )
        self.container.n_qubits = n_qubits
        self._service_map: Dict[str, str] = {}  # crane_id → service_name
        # ── 真实 OS 进程管理 ──
        self._pm = pm  # ProcessManager 引用
        self._process_map: Dict[str, int] = {}  # crane_id → pid
        self._pid_crane_map: Dict[int, str] = {}  # pid → crane_id
        self._real_processes: Dict[int, subprocess.Popen] = {}  # pid → subprocess
    
    def _ensure_pm(self) -> 'ProcessManager':
        """确保 ProcessManager 可用"""
        if self._pm is None and _OS_AVAILABLE:
            self._pm = ProcessManager()
        return self._pm
    
    def set_process_manager(self, pm: 'ProcessManager') -> None:
        """设置 ProcessManager 引用"""
        self._pm = pm
    
    def add_crane_service(self, crane_id: str,
                          dependencies: Optional[List[str]] = None) -> str:
        """将纸鹤添加为容器微服务 + 创建真实 OS 进程"""
        service_name = f"crane_{crane_id}"
        self.container.add_microservice(service_name, dependencies=dependencies)
        self._service_map[crane_id] = service_name
        
        # ── 创建真实 OS 进程 ──
        if _OS_AVAILABLE:
            pm = self._ensure_pm()
            # 创建 PCB 进程
            pcb = pm.spawn(
                name=f"crane_{crane_id}",
                domain="user",
                priority=0,
                quantum_required=True,
                cmdline=f"crane_service --id {crane_id} --qubits {self.container.n_qubits}",
            )
            self._process_map[crane_id] = pcb.pid
            self._pid_crane_map[pcb.pid] = crane_id
            # 设置进程状态为 READY
            pm.set_state(pcb.pid, ProcessState.READY)
        
        return service_name
    
    def create_crane_container(self, cranes_info: List[Dict],
                                container_id: str = "") -> 'ContainerBridge':
        """
        批量创建纸鹤容器 + 真实 OS 进程
        
        cranes_info: [
            {'crane_id': 'crane_1', 'dependencies': [], 'n_qubits': 4},
            {'crane_id': 'crane_2', 'dependencies': ['crane_1'], 'n_qubits': 8},
            ...
        ]
        
        每个 crane 创建:
          1. QuantumContainer 微服务
          2. OS PCB 进程 (ProcessManager.spawn)
          3. 可选: 真实子进程 (subprocess.Popen)
        """
        if container_id:
            self.container.container_id = container_id
        
        for info in cranes_info:
            deps = info.get('dependencies')
            service_deps = [
                self._service_map.get(d, f"crane_{d}")
                for d in (deps or [])
            ]
            self.add_crane_service(info['crane_id'], dependencies=service_deps)
            
            # 如果配置了真实子进程, 启动它
            if info.get('spawn_real_process', False):
                self.spawn_real_process(info['crane_id'])
        
        return self
    
    def spawn_real_process(self, crane_id: str, cmd: Optional[str] = None) -> Optional[int]:
        """
        为纸鹤创建真实子进程
        
        Args:
            crane_id: 纸鹤 ID
            cmd: 自定义命令, 默认使用纸鹤服务命令
        
        Returns:
            pid: 子进程 PID
        """
        if not cmd:
            cmd = f"python -c \"from papercrane.quantum_bridge.container_bridge import CraneService; CraneService('{crane_id}').run()\""
        
        try:
            proc = subprocess.Popen(
                cmd,
                shell=True,
                stdout=subprocess.PIPE,
                stderr=subprocess.PIPE,
                stdin=subprocess.PIPE,
                preexec_fn=os.setsid if os.name == 'posix' else None,
            )
            # 更新进程映射
            if crane_id in self._process_map:
                pcb_pid = self._process_map[crane_id]
                self._real_processes[pcb_pid] = proc
            else:
                self._real_processes[proc.pid] = proc
                self._process_map[crane_id] = proc.pid
                self._pid_crane_map[proc.pid] = crane_id
            
            return proc.pid
        except Exception as e:
            print(f"Failed to spawn real process for {crane_id}: {e}")
            return None
    
    def start_process(self, crane_id: str) -> bool:
        """启动纸鹤进程"""
        if crane_id not in self._process_map:
            return False
        pid = self._process_map[crane_id]
        
        if _OS_AVAILABLE and self._pm:
            self._pm.set_state(pid, ProcessState.RUNNING)
        
        # 如果有真实子进程, 发送启动信号
        if pid in self._real_processes:
            proc = self._real_processes[pid]
            if proc.poll() is None:
                return True
            else:
                del self._real_processes[pid]
                return self.spawn_real_process(crane_id) is not None
        
        return True
    
    def stop_process(self, crane_id: str) -> bool:
        """停止纸鹤进程"""
        if crane_id not in self._process_map:
            return False
        pid = self._process_map[crane_id]
        
        if _OS_AVAILABLE and self._pm:
            self._pm.set_state(pid, ProcessState.BLOCKED)
        
        # 如果有真实子进程, 发送停止信号
        if pid in self._real_processes:
            proc = self._real_processes[pid]
            try:
                if os.name == 'posix':
                    os.killpg(os.getpgid(proc.pid), signal.SIGTERM)
                else:
                    proc.terminate()
                proc.wait(timeout=5)
                return True
            except Exception:
                proc.kill()
                return True
        
        return True
    
    def restart_process(self, crane_id: str) -> bool:
        """重启纸鹤进程"""
        self.stop_process(crane_id)
        return self.start_process(crane_id)
    
    def kill_process(self, crane_id: str) -> bool:
        """强制终止纸鹤进程"""
        if crane_id not in self._process_map:
            return False
        pid = self._process_map[crane_id]
        
        if _OS_AVAILABLE and self._pm:
            self._pm.kill(pid)
        
        # 如果有真实子进程, 强制杀死
        if pid in self._real_processes:
            proc = self._real_processes[pid]
            try:
                if os.name == 'posix':
                    os.killpg(os.getpgid(proc.pid), signal.SIGKILL)
                else:
                    proc.kill()
                proc.wait(timeout=3)
            except Exception:
                pass
            del self._real_processes[pid]
        
        return True
    
    def get_process_status(self, crane_id: str) -> Dict:
        """获取纸鹤进程状态"""
        if crane_id not in self._process_map:
            return {"crane_id": crane_id, "status": "not_found"}
        
        pid = self._process_map[crane_id]
        status = {"crane_id": crane_id, "pid": pid}
        
        if _OS_AVAILABLE and self._pm:
            pcb = self._pm.get(pid)
            if pcb:
                status["pcb_state"] = pcb.state.name
                status["priority"] = pcb.priority
                status["domain"] = pcb.domain
                status["quantum_required"] = pcb.quantum_required
                status["cpu_time_ms"] = pcb.cpu_time_ns / 1e6
        
        if pid in self._real_processes:
            proc = self._real_processes[pid]
            poll = proc.poll()
            status["real_process"] = True
            status["running"] = poll is None
            status["exit_code"] = poll if poll is not None else None
        
        return status
    
    def get_all_processes(self) -> List[Dict]:
        """获取所有纸鹤进程状态"""
        return [self.get_process_status(crane_id) for crane_id in self._process_map.keys()]
    
    def take_snapshot(self, tag: str = "") -> str:
        """拍摄容器快照 + 进程状态快照"""
        snapshot_id = self.container.take_snapshot(tag=tag)
        # 附加进程状态到快照
        proc_states = self.get_all_processes()
        for snap in self.container.snapshots:
            if snap.get('snapshot_id') == snapshot_id:
                snap['process_states'] = proc_states
                break
        return snapshot_id
    
    def restore_snapshot(self, snapshot_id: str) -> Dict:
        """恢复到指定快照 + 恢复进程状态"""
        result = self.container.restore_snapshot(snapshot_id)
        # 恢复进程状态
        for snap in self.container.snapshots:
            if snap.get('snapshot_id') == snapshot_id:
                proc_states = snap.get('process_states', [])
                for ps in proc_states:
                    crane_id = ps.get('crane_id')
                    if crane_id and ps.get('running', False):
                        self.start_process(crane_id)
                break
        return result
    
    def get_quantum_info(self) -> Dict:
        """获取容器量子信息"""
        return self.container.get_quantum_info()
    
    def get_entanglement_network(self) -> List[Tuple[str, str, float]]:
        """获取纠缠网络"""
        return list(self.container.entanglement_network)
    
    def get_container_stats(self) -> Dict:
        """获取容器统计 (包含进程信息)"""
        info = self.get_quantum_info()
        info['container_id'] = self.container.container_id
        info['image'] = self.container.image
        info['n_snapshots'] = len(self.container.snapshots)
        info['service_map'] = self._service_map
        info['process_count'] = len(self._process_map)
        info['processes'] = self.get_all_processes()
        info['os_available'] = _OS_AVAILABLE
        return info
    
    def list_snapshots(self) -> List[Dict]:
        """列出所有快照"""
        return list(self.container.snapshots)


class CraneService:
    """
    纸鹤微服务运行时
    
    作为独立进程运行的纸鹤服务, 处理量子通信任务。
    """
    
    def __init__(self, crane_id: str):
        self.crane_id = crane_id
        self.running = True
    
    def run(self):
        """运行纸鹤服务"""
        print(f"[CraneService:{self.crane_id}] Starting...")
        try:
            while self.running:
                pass
        except KeyboardInterrupt:
            pass
        print(f"[CraneService:{self.crane_id}] Stopped")


class RenderContainerBridge:
    """
    渲染服务容器桥接层 (String World + Watt-rt Rust 加速渲染)
    
    将量子波态渲染服务封装为 QuantumContainer 微服务:
      - StringWorldRenderer 8种可视化模式
      - Watt-rt Rust 加速渲染引擎
      - RenderService 5-pass 渲染管线
      - 量子波场实时生成与渲染
    
    架构:
      QuantumContainer ──► RenderService ──► StringWorldRenderer
                                              └── WattRenderBridge (Rust FFI)
    """
    
    _RENDER_SERVICE_AVAILABLE = False
    _WATT_RENDER_AVAILABLE = False
    
    def __init__(self, container_id: str = "render_service_1", width: int = 1920, height: int = 1080):
        self.container_id = container_id
        self.width = width
        self.height = height
        self._render_service = None
        self._watt_render = None
        self._string_world_renderer = None
        self._init_render_service()
    
    def _init_render_service(self):
        """初始化渲染服务"""
        try:
            from weave_summer_os.services.render_service import RenderService
            from weave_summer_os.services.watt_render import WattRenderBridge
            from weave_summer_os.services.string_world_renderer import StringWorldRenderer
            
            self._render_service = RenderService(width=self.width, height=self.height)
            self._render_service.start()
            
            self._watt_render = WattRenderBridge(width=self.width, height=self.height)
            if self._watt_render.is_available():
                self._watt_render.create_tracer()
            
            self._string_world_renderer = StringWorldRenderer(width=self.width, height=self.height)
            
            self._RENDER_SERVICE_AVAILABLE = True
            self._WATT_RENDER_AVAILABLE = self._watt_render.is_available()
            
        except Exception:
            pass
    
    def is_available(self) -> bool:
        """检查渲染服务是否可用"""
        return self._RENDER_SERVICE_AVAILABLE
    
    def render_frame(self, mode: str = "FULL_FUSION") -> Dict[str, Any]:
        """渲染一帧量子波场"""
        if not self.is_available():
            return {"ok": False, "error": "render service not available"}
        
        if self._string_world_renderer:
            try:
                from weave_summer_os.services.string_world_renderer import StringWorldMode
                mode_enum = StringWorldMode[mode.upper()]
                self._string_world_renderer.set_mode(mode_enum)
            except Exception:
                pass
        
        if self._render_service:
            frame = self._render_service.render()
            stats = self._render_service.stats()
            
            result = {
                "ok": True,
                "width": frame.width,
                "height": frame.height,
                "energy": round(frame.energy(), 6),
                "coherence": round(frame.mean_coherence(), 6),
                "pipeline": frame.pipeline,
                "stats": stats,
            }
            
            if self._watt_render and self._watt_render.is_available():
                result["watt_render"] = True
                result["watt_mode"] = self._watt_render.mode
            else:
                result["watt_render"] = False
            
            return result
        
        return {"ok": False, "error": "render service not initialized"}
    
    def render_wavefield(self) -> Dict[str, Any]:
        """生成并返回量子波场数据"""
        if not self.is_available():
            return {"ok": False, "error": "render service not available"}
        
        if self._render_service:
            frame = self._render_service.render()
            psi = frame.psi
            mag = np.abs(psi)
            phase = np.angle(psi)
            
            return {
                "ok": True,
                "shape": psi.shape,
                "energy": round(np.sum(mag ** 2), 6),
                "mean_magnitude": round(np.mean(mag), 6),
                "mean_phase": round(np.mean(phase), 6),
            }
        
        return {"ok": False, "error": "render service not initialized"}
    
    def set_visualization_mode(self, mode: str) -> bool:
        """设置 String World 可视化模式"""
        if not self.is_available():
            return False
        
        if self._render_service:
            self._render_service.set_string_world_mode(mode)
            return True
        
        if self._string_world_renderer:
            try:
                from weave_summer_os.services.string_world_renderer import StringWorldMode
                mode_enum = StringWorldMode[mode.upper()]
                self._string_world_renderer.set_mode(mode_enum)
                return True
            except Exception:
                pass
        
        return False
    
    def get_render_stats(self) -> Dict[str, Any]:
        """获取渲染统计信息"""
        if not self.is_available():
            return {}
        
        if self._render_service:
            return self._render_service.stats()
        
        return {}
    
    def run_benchmark(self) -> Dict[str, Any]:
        """运行渲染性能基准测试"""
        result = {"python": {}}
        
        if self._render_service:
            start = time.time()
            for _ in range(10):
                self._render_service.render()
            elapsed = (time.time() - start) * 1000
            result["python"]["avg_ms_per_frame"] = elapsed / 10.0
        
        if self._watt_render and self._watt_render.is_available():
            times = self._watt_render.benchmark()
            result["watt-rt"] = times
        
        return result
    
    def start(self) -> bool:
        """启动渲染服务"""
        if self._render_service:
            return self._render_service.start()
        return False
    
    def stop(self) -> None:
        """停止渲染服务"""
        if self._render_service:
            self._render_service.stop()
    
    def create_container(self) -> QuantumContainer:
        """创建包含渲染服务的量子容器"""
        container = QuantumContainer(
            container_id=self.container_id,
            image="string-world-render:latest"
        )
        container.add_microservice("string_world_renderer", dependencies=[])
        container.add_microservice("watt_rt_renderer", dependencies=["string_world_renderer"])
        
        if self.is_available():
            container.metadata["render_width"] = self.width
            container.metadata["render_height"] = self.height
            container.metadata["watt_enabled"] = self._WATT_RENDER_AVAILABLE
            container.metadata["string_world_modes"] = [
                "STRING_VIBRATION", "CALABI_YAU", "PROBABILITY_CLOUD",
                "QUANTUM_STATE", "KALUZA_KLEIN", "DIFFERENTIAL_GEOMETRY",
                "BRANE", "FULL_FUSION"
            ]
        
        return container
    
    def __del__(self):
        """清理资源"""
        self.stop()
