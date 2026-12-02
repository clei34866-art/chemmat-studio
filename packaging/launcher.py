"""Standalone Windows Desktop Launcher for ChemMat Studio (PyInstaller entry point).

Automatically:
1. Resolves bundled `frontend/dist`, writable local `data/` (SQLite Sample Library), and external `plugins/`.
2. Finds an available localhost port starting at 8000 (restricted strictly to 127.0.0.1).
3. Opens the user's default browser once FastAPI/Uvicorn is ready.
"""
from __future__ import annotations

import os
from pathlib import Path
import socket
import sys
import threading
import time
import webbrowser


def resolve_runtime_paths() -> dict[str, Path]:
    """Resolve resource & writable user-data directories for both dev and PyInstaller frozen builds."""
    if getattr(sys, "frozen", False) and hasattr(sys, "_MEIPASS"):
        bundle_root = Path(getattr(sys, "_MEIPASS")).resolve()
        exe_dir = Path(sys.executable).resolve().parent
        frontend_dist = bundle_root / "frontend" / "dist"
        data_dir = exe_dir / "data"
        plugins_dir = exe_dir / "plugins"
    else:
        repo_root = Path(__file__).resolve().parents[1]
        frontend_dist = repo_root / "frontend" / "dist"
        data_dir = repo_root / "backend" / "data"
        plugins_dir = repo_root / "plugins"
    data_dir.mkdir(parents=True, exist_ok=True)
    return {
        "frontend_dist": frontend_dist,
        "data_dir": data_dir,
        "plugins_dir": plugins_dir,
    }


def find_free_local_port(preferred: int = 8000, max_tries: int = 30) -> int:
    for p in range(preferred, preferred + max_tries):
        with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as s:
            try:
                s.bind(("127.0.0.1", p))
                return p
            except OSError:
                continue
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as s:
        s.bind(("127.0.0.1", 0))
        return int(s.getsockname()[1])


def parse_launcher_options(argv: list[str], env: dict[str, str]) -> tuple[int, bool]:
    """Parse preferred localhost port and whether to auto-open a browser window."""
    raw_port = env.get("CHEMMAT_PORT", "8000").strip()
    try:
        parsed_port = int(raw_port)
        preferred_port = parsed_port if 1024 <= parsed_port <= 65535 else 8000
    except ValueError:
        preferred_port = 8000

    no_browser_env = env.get("CHEMMAT_NO_BROWSER", "").strip().lower() in {"1", "true", "yes"}
    open_browser = ("--no-browser" not in argv) and (not no_browser_env)
    return preferred_port, open_browser


def main() -> None:
    paths = resolve_runtime_paths()
    preferred_port, open_browser = parse_launcher_options(sys.argv[1:], dict(os.environ))
    port = find_free_local_port(preferred_port)

    os.environ["CHEMMAT_FRONTEND_DIST"] = str(paths["frontend_dist"])
    os.environ["CHEMMAT_LIBRARY_DB"] = str(paths["data_dir"] / "chemmat_library.db")
    os.environ["CHEMMAT_PLUGINS_DIR"] = str(paths["plugins_dir"])
    os.environ["CHEMMAT_CORS_ORIGINS"] = f"http://127.0.0.1:{port},http://localhost:{port}"

    # Ensure backend package is importable in dev mode
    if not getattr(sys, "frozen", False):
        backend_dir = Path(__file__).resolve().parents[1] / "backend"
        if str(backend_dir) not in sys.path:
            sys.path.insert(0, str(backend_dir))

    url = f"http://127.0.0.1:{port}/"
    print(f"==========================================")
    print(f"  ChemMat Studio (Local-First Workbench)")
    print(f"  URL:     {url}")
    print(f"  Data:    {paths['data_dir']}")
    print(f"  Plugins: {paths['plugins_dir']}")
    print(f"  Press Ctrl+C to stop.")
    print(f"==========================================")

    if open_browser:
        def _open_browser() -> None:
            time.sleep(1.5)
            webbrowser.open(url)

        threading.Thread(target=_open_browser, daemon=True).start()

    import uvicorn
    from app.main import app

    uvicorn.run(app, host="127.0.0.1", port=port, log_level="warning")


if __name__ == "__main__":
    main()
