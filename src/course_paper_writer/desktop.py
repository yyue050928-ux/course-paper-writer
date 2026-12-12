"""Native desktop client powered by PyWebView (Edge WebView2 / macOS WKWebView) + local FastAPI."""

from __future__ import annotations

import argparse
import os
import runpy
import socket
import sys
import threading
import time
import traceback
import urllib.request
from dataclasses import replace
from pathlib import Path
from typing import Sequence


def run_internal_sandbox_script(script_path: str | Path) -> int:
    """Execute a generated Python analysis script when running inside a frozen desktop bundle."""
    target = Path(script_path).resolve()
    if not target.is_file():
        sys.stderr.write(f"Sandbox script not found: {target}\n")
        return 2
    os.environ.setdefault("MPLBACKEND", "Agg")
    os.environ.setdefault("PYTHONIOENCODING", "utf-8")
    os.environ.setdefault("PYTHONUTF8", "1")
    old_argv = sys.argv[:]
    sys.argv = [str(target)]
    try:
        runpy.run_path(str(target), run_name="__main__")
        return 0
    except SystemExit as exc:
        code = exc.code
        return int(code) if isinstance(code, int) else (0 if code is None else 1)
    except Exception:
        traceback.print_exc(file=sys.stderr)
        return 1
    finally:
        sys.argv = old_argv


def maybe_handle_internal_sandbox(argv: Sequence[str] | None = None) -> None:
    """Intercept internal helper flags before loading GUI/server dependencies."""
    args = list(sys.argv if argv is None else argv)
    if len(args) >= 3 and args[1] == "--internal-sandbox-exec":
        raise SystemExit(run_internal_sandbox_script(args[2]))
    if len(args) >= 2 and args[1] == "--internal-mcp-server":
        from course_paper_writer.mcp_bridge import run_mcp_bridge

        raise SystemExit(run_mcp_bridge(args[2:]))


def find_free_port(host: str = "127.0.0.1") -> int:
    """Reserve and return an available ephemeral localhost port."""
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as sock:
        sock.bind((host, 0))
        sock.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
        return int(sock.getsockname()[1])


def wait_for_health(base_url: str, *, timeout_sec: float = 20.0) -> bool:
    """Poll `/api/health` bypassing any system HTTP proxy until the embedded backend is ready."""
    opener = urllib.request.build_opener(urllib.request.ProxyHandler({}))
    health_url = f"{base_url.rstrip('/')}/api/health"
    deadline = time.monotonic() + timeout_sec
    while time.monotonic() < deadline:
        try:
            with opener.open(health_url, timeout=1.5) as resp:
                if resp.status == 200:
                    return True
        except Exception:
            pass
        time.sleep(0.15)
    return False


def _ensure_std_streams(log_path: Path) -> None:
    """Prevent crashes in PyInstaller windowed mode where sys.stdout / sys.stderr may be None."""
    log_path.parent.mkdir(parents=True, exist_ok=True)
    if sys.stdout is None:
        sys.stdout = open(log_path, "a", encoding="utf-8")  # noqa: SIM115
    if sys.stderr is None:
        sys.stderr = open(log_path, "a", encoding="utf-8")  # noqa: SIM115


class WindowControlApi:
    """JS bridge for the custom (frameless) title bar: minimize / maximize / close / edge resize."""

    def __init__(self, frameless: bool) -> None:
        self._frameless = frameless
        self._window = None
        self._restore_rect: tuple[int, int, int, int] | None = None

    def bind(self, window) -> None:  # noqa: ANN001
        self._window = window

    # ---- helpers -------------------------------------------------------
    def _hwnd(self) -> int | None:
        try:
            return int(self._window.native.Handle.ToInt64())  # type: ignore[union-attr]
        except Exception:
            return None

    def _scale(self, hwnd: int) -> float:
        try:
            import ctypes

            dpi = ctypes.windll.user32.GetDpiForWindow(hwnd)
            return dpi / 96.0 if dpi else 1.0
        except Exception:
            return 1.0

    @staticmethod
    def _set_pos(hwnd: int, x: int, y: int, w: int, h: int) -> None:
        import ctypes

        SWP_NOZORDER, SWP_NOACTIVATE = 0x0004, 0x0010
        ctypes.windll.user32.SetWindowPos(hwnd, None, x, y, w, h, SWP_NOZORDER | SWP_NOACTIVATE)

    # ---- exposed to JS -------------------------------------------------
    def window_info(self) -> dict:
        return {"frameless": self._frameless, "maximized": self._restore_rect is not None}

    def minimize(self) -> None:
        if self._window is not None:
            self._window.minimize()

    def toggle_maximize(self) -> bool:
        """Maximize to the monitor work area (keeps taskbar visible) or restore previous bounds."""
        hwnd = self._hwnd()
        if hwnd is None or sys.platform != "win32":
            return False
        import ctypes
        from ctypes import wintypes

        if self._restore_rect is not None:
            self._set_pos(hwnd, *self._restore_rect)
            self._restore_rect = None
            return False

        rect = wintypes.RECT()
        ctypes.windll.user32.GetWindowRect(hwnd, ctypes.byref(rect))

        class MONITORINFO(ctypes.Structure):
            _fields_ = [
                ("cbSize", wintypes.DWORD),
                ("rcMonitor", wintypes.RECT),
                ("rcWork", wintypes.RECT),
                ("dwFlags", wintypes.DWORD),
            ]

        info = MONITORINFO()
        info.cbSize = ctypes.sizeof(MONITORINFO)
        monitor = ctypes.windll.user32.MonitorFromWindow(hwnd, 2)  # MONITOR_DEFAULTTONEAREST
        if not ctypes.windll.user32.GetMonitorInfoW(monitor, ctypes.byref(info)):
            return False
        self._restore_rect = (rect.left, rect.top, rect.right - rect.left, rect.bottom - rect.top)
        work = info.rcWork
        self._set_pos(hwnd, work.left, work.top, work.right - work.left, work.bottom - work.top)
        return True

    def get_bounds(self) -> dict | None:
        """Current window rect in logical px (used as the anchor for edge resizing)."""
        hwnd = self._hwnd()
        if hwnd is None or sys.platform != "win32":
            return None
        import ctypes
        from ctypes import wintypes

        rect = wintypes.RECT()
        ctypes.windll.user32.GetWindowRect(hwnd, ctypes.byref(rect))
        s = self._scale(hwnd)
        return {
            "x": rect.left / s,
            "y": rect.top / s,
            "width": (rect.right - rect.left) / s,
            "height": (rect.bottom - rect.top) / s,
        }

    def set_bounds(self, x: float, y: float, width: float, height: float) -> None:
        """Move + resize in one call (logical px from JS) for custom edge resizing."""
        hwnd = self._hwnd()
        if hwnd is None or sys.platform != "win32":
            return
        self._restore_rect = None
        s = self._scale(hwnd)
        self._set_pos(hwnd, round(x * s), round(y * s), round(width * s), round(height * s))

    def close(self) -> None:
        if self._window is not None:
            self._window.destroy()


def build_desktop_settings(*, port: int, data_dir: Path | None = None):
    """Build Settings configured for local single-user native desktop usage."""
    from course_paper_writer.config import Settings, default_desktop_data_dir, is_frozen_bundle

    os.environ["CPW_DESKTOP_MODE"] = "true"
    base = Settings.from_env()
    resolved_data_dir = (
        Path(data_dir).resolve()
        if data_dir is not None
        else (default_desktop_data_dir() if is_frozen_bundle() else base.data_dir)
    )
    return replace(
        base,
        data_dir=resolved_data_dir,
        desktop_mode=True,
        allow_user_api_keys=True,
        cors_origins=(f"http://127.0.0.1:{port}", f"http://localhost:{port}"),
    )


def launch_desktop(
    *,
    port: int | None = None,
    debug: bool = False,
    data_dir: Path | None = None,
) -> int:
    """Start embedded FastAPI backend and open the native PyWebView window."""
    import uvicorn

    from course_paper_writer.server.api import create_app

    chosen_port = port or find_free_port("127.0.0.1")
    cfg = build_desktop_settings(port=chosen_port, data_dir=data_dir)
    cfg.ensure_dirs()
    _ensure_std_streams(cfg.data_dir / "desktop.log")

    dist_index = cfg.frontend_dist_dir / "index.html"
    if not dist_index.is_file():
        sys.stderr.write(
            f"未找到前端构建产物：{dist_index}\n"
            "请先在项目根目录执行：\n"
            "  cd frontend && npm install && npm run build\n"
        )
        return 1

    try:
        import webview
    except ImportError:
        sys.stderr.write(
            "未安装 pywebview 桌面运行时依赖。\n"
            '请运行：pip install -e ".[desktop]" 或 pip install pywebview\n'
        )
        return 1

    app = create_app(settings=cfg)
    uv_config = uvicorn.Config(
        app,
        host="127.0.0.1",
        port=chosen_port,
        log_level="warning",
        log_config=None,
    )
    server = uvicorn.Server(uv_config)
    server_thread = threading.Thread(target=server.run, name="cpw-uvicorn", daemon=True)
    server_thread.start()

    url = f"http://127.0.0.1:{chosen_port}"
    if not wait_for_health(url, timeout_sec=20.0):
        server.should_exit = True
        sys.stderr.write(f"本地服务启动超时（{url}）。请检查 {cfg.data_dir / 'desktop.log'}。\n")
        return 1

    webview.settings["ALLOW_DOWNLOADS"] = True
    webview.settings["OPEN_EXTERNAL_LINKS_IN_BROWSER"] = True
    # Only blank areas explicitly tagged with this class start a window drag (not buttons inside).
    webview.settings["DRAG_REGION_DIRECT_TARGET_ONLY"] = True

    # Windows: hide the native title bar and render minimize/maximize/close inside the page.
    frameless = sys.platform == "win32"
    control_api = WindowControlApi(frameless=frameless)

    storage_dir = cfg.data_dir / "webview_storage"
    storage_dir.mkdir(parents=True, exist_ok=True)

    window = webview.create_window(
        title="Course Paper Writer",
        url=url,
        js_api=control_api,
        frameless=frameless,
        easy_drag=False,
        shadow=True,
        width=1360,
        height=860,
        min_size=(900, 640),
        background_color="#FAF9F5",
        text_select=True,
    )

    def _on_closed() -> None:
        server.should_exit = True

    control_api.bind(window)
    window.events.closed += _on_closed

    try:
        webview.start(
            debug=debug,
            private_mode=False,
            storage_path=str(storage_dir),
        )
    finally:
        server.should_exit = True
        server_thread.join(timeout=3.0)

    return 0


def main(argv: Sequence[str] | None = None) -> None:
    maybe_handle_internal_sandbox(argv)

    parser = argparse.ArgumentParser(description="Launch Course Paper Writer native desktop client.")
    parser.add_argument("--port", type=int, default=None, help="Optional fixed localhost port (default: auto).")
    parser.add_argument("--debug", action="store_true", help="Enable WebView DevTools for debugging.")
    parser.add_argument("--data-dir", type=Path, default=None, help="Override local data storage directory.")
    args = parser.parse_args(None if argv is None else list(argv)[1:])

    raise SystemExit(launch_desktop(port=args.port, debug=args.debug, data_dir=args.data_dir))


if __name__ == "__main__":
    main()
