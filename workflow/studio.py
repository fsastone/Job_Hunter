"""
Launch Job Hunter Resume Studio (Local Web UI + FastAPI).

Usage:
    python workflow/studio.py
    python workflow/studio.py --auto-shutdown 6
    python workflow/studio.py --port 8765 --no-browser
"""

import argparse
import io
import os
import shutil
import subprocess
import sys
import threading
import time
import urllib.request
import webbrowser
from pathlib import Path

import uvicorn

if sys.stdout is None:
    sys.stdout = open(os.devnull, "w", encoding="utf-8")
if sys.stderr is None:
    sys.stderr = open(os.devnull, "w", encoding="utf-8")

if sys.platform == "win32":
    if hasattr(sys.stdout, "buffer") and not isinstance(sys.stdout, io.TextIOWrapper):
        sys.stdout = io.TextIOWrapper(sys.stdout.buffer, encoding="utf-8", line_buffering=True)
    elif hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8", line_buffering=True)

PROJECT_ROOT = Path(__file__).resolve().parent.parent
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))


def _is_server_running(url: str) -> bool:
    try:
        with urllib.request.urlopen(f"{url}/api/health", timeout=0.8) as resp:
            return resp.status == 200
    except Exception:
        return False


def _open_in_browser(url: str, browser: str = "default"):
    """Open URL in specified browser (e.g. 'edge', 'chrome'), falling back to system default."""
    b = (browser or "default").strip().lower()
    if b == "edge" and sys.platform == "win32":
        candidates = [
            shutil.which("msedge"),
            r"C:\Program Files (x86)\Microsoft\Edge\Application\msedge.exe",
            r"C:\Program Files\Microsoft\Edge\Application\msedge.exe",
        ]
        for exe in candidates:
            if exe and Path(exe).exists():
                subprocess.Popen([exe, url], creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
                return
    elif b == "chrome" and sys.platform == "win32":
        candidates = [
            shutil.which("chrome"),
            r"C:\Program Files\Google\Chrome\Application\chrome.exe",
            r"C:\Program Files (x86)\Google\Chrome\Application\chrome.exe",
        ]
        for exe in candidates:
            if exe and Path(exe).exists():
                subprocess.Popen([exe, url], creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
                return
    webbrowser.open(url)


def _open_browser_when_ready(url: str, browser: str = "default"):
    for _ in range(40):
        if _is_server_running(url):
            _open_in_browser(url, browser)
            return
        time.sleep(0.2)
    _open_in_browser(url, browser)


def main():
    parser = argparse.ArgumentParser(description="啟動 Job Hunter Resume Studio")
    parser.add_argument("--host", type=str, default="127.0.0.1")
    parser.add_argument("--port", type=int, default=8765)
    parser.add_argument("--no-browser", action="store_true", help="啟動後不自動開啟瀏覽器")
    parser.add_argument(
        "--browser",
        type=str,
        default="default",
        choices=["default", "edge", "chrome"],
        help="指定開啟 Studio 的瀏覽器（預設依系統設定）",
    )
    parser.add_argument(
        "--auto-shutdown",
        type=float,
        default=0,
        help="所有 Studio 網頁分頁關閉後，等待指定秒數自動關閉伺服器（0 表示不自動關閉）",
    )
    args = parser.parse_args()

    url = f"http://{args.host}:{args.port}"

    # Single-instance check: if already running, just open the browser tab and exit
    if _is_server_running(url):
        if not args.no_browser:
            _open_in_browser(url, args.browser)
        return

    if args.auto_shutdown > 0:
        os.environ["STUDIO_AUTO_SHUTDOWN_SECONDS"] = str(args.auto_shutdown)

    if sys.stdout is not None:
        print(f"[Studio] 正在啟動 Job Hunter Resume Studio: {url}")

    if not args.no_browser:
        threading.Thread(target=_open_browser_when_ready, args=(url, args.browser), daemon=True).start()

    # Under pythonw.exe (windowless), disable uvicorn's default console log_config to prevent stream errors
    log_config = None if sys.stdout is None else uvicorn.config.LOGGING_CONFIG

    uvicorn.run(
        "backend.api.studio_server:app",
        host=args.host,
        port=args.port,
        reload=False,
        log_config=log_config,
    )


if __name__ == "__main__":
    main()
