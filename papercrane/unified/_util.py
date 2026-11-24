# internal helpers
from __future__ import annotations
import hashlib
import json
import os
import subprocess
import time
from pathlib import Path


def sha256_bytes(b: bytes) -> str:
    return hashlib.sha256(b).hexdigest()


def sha256s(s: str) -> str:
    return sha256_bytes(s.encode("utf-8"))


def safe_join(root: Path, rel) -> Path:
    """Resolve rel inside root; refuse escapes."""
    p = (Path(root) / str(rel)).resolve()
    r = Path(root).resolve()
    try:
        p.relative_to(r)
    except ValueError:
        raise ValueError("path escapes sandbox: %s" % rel)
    return p


def snapshot_files(root: Path, skip=(".pc",)):
    """rel -> bytes for every regular file under root (minus skip dirs)."""
    out = {}
    root = Path(root)
    for f in sorted(root.rglob("*")):
        if not f.is_file():
            continue
        rel = f.relative_to(root).as_posix()
        if any(rel == s or rel.startswith(s + "/") for s in skip):
            continue
        out[rel] = f.read_bytes()
    return out


def file_hashes(root: Path, skip=(".pc",)):
    return {rel: sha256_bytes(b) for rel, b in snapshot_files(root, skip).items()}


def restore_files(root: Path, files: dict):
    root = Path(root)
    # clear existing (except skip handled by caller)
    for rel, data in files.items():
        p = safe_join(root, rel)
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_bytes(data)


def write_json(path: Path, obj):
    """通过临时文件 + 改名写入,读者要么看到旧文件,要么看到新文件。

    旧版本是 open(path, 'w') —— 先截断再写。读者落在这两步之间就会读到**空文件**,
    这不是理论问题:一个空的 guard 状态文件让异常从 extra 段落里抛出去,把整场 590 项
    自检带停在第 133 项上。同一个缺陷在本项目里已经修过一次(分层台账),这里是第二处。
    """
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_name(path.name + '.tmp')
    with open(str(tmp), 'w', encoding='utf-8', newline='\n') as _f:
        _f.write(json.dumps(obj, ensure_ascii=False, indent=1))
        _f.flush()
        os.fsync(_f.fileno())
    # Windows refuses to replace a file that a reader currently holds open, so a
    # concurrent reader turns the rename into PermissionError. Retrying is the
    # platform's answer; a reader holds the handle for microseconds and every
    # attempt that does NOT retry would surface as a spurious write failure.
    last = None
    for attempt in range(60):
        try:
            os.replace(str(tmp), str(path))
            return
        except PermissionError as exc:
            last = exc
            time.sleep(0.005)
    try:
        os.unlink(str(tmp))
    except OSError:
        pass
    raise last


def read_json(path: Path, default=None):
    """空文件按"还没写"处理,损坏的非空文件照旧大声抛。

    write_json 永远写不出空文件(json.dumps 至少产出 {}),所以空文件只可能是被截断的
    写;把它当成崩溃源,是让一个缓存文件有权停掉整场自检。反过来,非空但解析不了的
    内容仍然抛出——修复不能把"响亮失败"变成"静默降级"。
    """
    p = Path(path)
    # 改名替换在 Windows 上还有一个**读者侧**的窗口:替换正在进行时,open 读会被拒
    # (Errno 13)。它同样是瞬态的,所以读者也重试;重试到底仍然被拒才抛出去——
    # 持续被拒是真问题,不该被默认值掩盖。
    text = None
    last = None
    for _ in range(20):
        try:
            text = p.read_text(encoding="utf-8")
            break
        except FileNotFoundError:
            # 目标短暂不存在,与"还没写"是同一件事
            return default
        except PermissionError as exc:
            last = exc
            time.sleep(0.003)
    else:
        raise last
    if not text.strip():
        return default
    return json.loads(text)


def now_iso() -> str:
    return time.strftime("%Y-%m-%dT%H:%M:%S")


def run_cmd(cmd, cwd, timeout=60):
    """Run a command list (or shell string) capturing output."""
    r = subprocess.run(cmd, shell=isinstance(cmd, str), capture_output=True,
                       text=True, encoding="utf-8", errors="replace",
                       timeout=timeout, cwd=str(cwd))
    return r.returncode, (r.stdout or "") + (r.stderr or "")
