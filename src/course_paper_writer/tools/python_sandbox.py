"""Isolated Python sandbox supporting hardened Docker containers (production) and local subprocess (dev)."""

from __future__ import annotations

import os
import shutil
import subprocess
import sys
import time
from pathlib import Path
from typing import Any

MAX_OUTPUT_CHARS = 8_000


def build_docker_sandbox_command(
    *,
    work_dir: Path,
    script_name: str,
    docker_image: str,
    docker_bin: str = "docker",
) -> list[str]:
    """Build a hardened, network-disabled, resource-capped Docker container command."""
    return [
        docker_bin,
        "run",
        "--rm",
        "--network=none",
        "--cpus=1",
        "--memory=512m",
        "--pids-limit=64",
        "--read-only",
        "--cap-drop=ALL",
        "--security-opt=no-new-privileges",
        "--tmpfs",
        "/tmp:rw,noexec,nosuid,size=64m",
        "-e",
        "MPLBACKEND=Agg",
        "-e",
        "MPLCONFIGDIR=/tmp",
        "-e",
        "PYTHONIOENCODING=utf-8",
        "-e",
        "PYTHONUTF8=1",
        "-v",
        f"{work_dir.resolve()}:/workspace:rw",
        "-w",
        "/workspace",
        docker_image,
        "python",
        "-I",
        f"/workspace/{script_name}",
    ]


def _docker_ready(docker_image: str) -> str | None:
    docker_bin = shutil.which("docker")
    if not docker_bin:
        return None
    try:
        probe = subprocess.run(
            [docker_bin, "image", "inspect", docker_image],
            capture_output=True,
            timeout=5,
            check=False,
        )
        return docker_bin if probe.returncode == 0 else None
    except Exception:
        return None


def run_python_sandbox(
    *,
    code: str,
    purpose: str,
    sandbox_root: Path,
    session_id: str,
    input_files: list[str] | None = None,
    allowed_input_roots: list[Path] | None = None,
    timeout_sec: int = 20,
    backend: str = "auto",
    docker_image: str = "course-paper-sandbox:latest",
) -> dict[str, Any]:
    """Execute Python code inside a hardened Docker container (prod) or isolated subprocess (dev)."""
    timeout = max(5, min(int(timeout_sec), 60))
    work_dir = (sandbox_root / session_id).resolve()
    work_dir.mkdir(parents=True, exist_ok=True)

    # Resolve backend securely: explicit "docker" NEVER downgrades to host subprocess
    effective_backend = backend.lower().strip() or "auto"
    docker_bin: str | None = None
    if effective_backend == "docker":
        docker_bin = _docker_ready(docker_image)
        if not docker_bin:
            return {
                "ok": False,
                "purpose": purpose,
                "sandbox_backend": "docker",
                "error": (
                    f"生产模式强制要求 Docker 隔离沙箱（镜像 `{docker_image}`），"
                    "但当前环境未检测到可用的 Docker 引擎或沙箱镜像。请先构建 docker/sandbox.Dockerfile。"
                ),
            }
    elif effective_backend == "auto":
        docker_bin = _docker_ready(docker_image)
        effective_backend = "docker" if docker_bin else "local"
    else:
        effective_backend = "local"

    mounted: list[str] = []
    if input_files and allowed_input_roots:
        inputs_dir = work_dir / "inputs"
        inputs_dir.mkdir(exist_ok=True)
        for fp in input_files:
            raw = Path(fp)
            candidates = [raw.resolve()] if raw.is_absolute() else [(r / raw).resolve() for r in allowed_input_roots]
            for cand in candidates:
                if cand.is_file() and any(_is_within(cand, r.resolve()) for r in allowed_input_roots):
                    dest = inputs_dir / cand.name
                    shutil.copy2(cand, dest)
                    mounted.append(str(Path("inputs") / cand.name))
                    break

    before_files = {p.name: p.stat().st_mtime_ns for p in work_dir.iterdir() if p.is_file()}

    script_name = f"_run_{int(time.time() * 1000)}.py"
    script_path = work_dir / script_name
    script_path.write_text(code, encoding="utf-8")

    try:
        if effective_backend == "docker" and docker_bin:
            cmd = build_docker_sandbox_command(
                work_dir=work_dir,
                script_name=script_name,
                docker_image=docker_image,
                docker_bin=docker_bin,
            )
            proc = subprocess.run(
                cmd,
                capture_output=True,
                text=True,
                encoding="utf-8",
                errors="replace",
                timeout=timeout,
                check=False,
            )
        else:
            env = os.environ.copy()
            env["MPLBACKEND"] = "Agg"
            env["PYTHONIOENCODING"] = "utf-8"
            env["PYTHONUTF8"] = "1"
            if getattr(sys, "frozen", False):
                local_cmd = [sys.executable, "--internal-sandbox-exec", str(script_path)]
            else:
                local_cmd = [sys.executable, "-I", str(script_path)]
            proc = subprocess.run(
                local_cmd,
                cwd=str(work_dir),
                env=env,
                capture_output=True,
                text=True,
                encoding="utf-8",
                errors="replace",
                timeout=timeout,
                check=False,
            )
    except subprocess.TimeoutExpired:
        return {
            "ok": False,
            "purpose": purpose,
            "sandbox_backend": effective_backend,
            "error": f"脚本执行超过 {timeout} 秒被强制终止，请检查是否存在死循环或过大计算量。",
        }
    finally:
        script_path.unlink(missing_ok=True)

    generated: list[str] = []
    for p in sorted(work_dir.iterdir()):
        if not p.is_file() or p.name.startswith("_run_"):
            continue
        prev = before_files.get(p.name)
        if prev is None or p.stat().st_mtime_ns > prev:
            generated.append(str(p))

    return {
        "ok": proc.returncode == 0,
        "purpose": purpose,
        "sandbox_backend": effective_backend,
        "exit_code": proc.returncode,
        "mounted_inputs": mounted,
        "stdout": proc.stdout[:MAX_OUTPUT_CHARS],
        "stderr": proc.stderr[:MAX_OUTPUT_CHARS],
        "generated_files": generated,
    }


def _is_within(path: Path, root: Path) -> bool:
    try:
        path.relative_to(root)
        return True
    except ValueError:
        return False
