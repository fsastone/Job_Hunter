"""
Launch Job Hunter Resume Studio (Local Web UI + FastAPI).

Usage:
    python workflow/studio.py
    python workflow/studio.py --port 8765 --no-browser
"""

import argparse
import io
import sys
import threading
import time
import webbrowser
from pathlib import Path

import uvicorn

if sys.platform == "win32":
    if hasattr(sys.stdout, "buffer") and not isinstance(sys.stdout, io.TextIOWrapper):
        sys.stdout = io.TextIOWrapper(sys.stdout.buffer, encoding="utf-8", line_buffering=True)
    elif hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8", line_buffering=True)

PROJECT_ROOT = Path(__file__).resolve().parent.parent
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))


def _open_browser_delayed(url: str):
    time.sleep(1.2)
    webbrowser.open(url)


def main():
    parser = argparse.ArgumentParser(description="啟動 Job Hunter Resume Studio")
    parser.add_argument("--host", type=str, default="127.0.0.1")
    parser.add_argument("--port", type=int, default=8765)
    parser.add_argument("--no-browser", action="store_true", help="啟動後不自動開啟瀏覽器")
    args = parser.parse_args()

    url = f"http://{args.host}:{args.port}"
    print(f"[Studio] 正在啟動 Job Hunter Resume Studio: {url}")
    if not args.no_browser:
        threading.Thread(target=_open_browser_delayed, args=(url,), daemon=True).start()

    uvicorn.run(
        "backend.api.studio_server:app",
        host=args.host,
        port=args.port,
        reload=False,
    )


if __name__ == "__main__":
    main()
