"""
Native Windows Executable Stub for NOVA Desktop
Locates the NOVA workspace and launches nova_orchestrator.py cleanly without a console window.
"""

from __future__ import annotations

import ctypes
import os
import subprocess
import sys
from pathlib import Path


def show_error(title: str, message: str) -> None:
    ctypes.windll.user32.MessageBoxW(0, message, title, 0x10)


def resolve_nova_home() -> Path | None:
    candidates: list[Path] = []

    env_home = os.environ.get("NOVA_HOME", "").strip()
    if env_home:
        candidates.append(Path(env_home))

    exe_dir = Path(sys.executable).resolve().parent if getattr(sys, "frozen", False) else Path(__file__).resolve().parent
    home_cfg = exe_dir / "nova_home.txt"
    if home_cfg.is_file():
        txt = home_cfg.read_text(encoding="utf-8", errors="ignore").strip()
        if txt:
            candidates.append(Path(txt))

    home = Path.home()
    candidates.extend([
        exe_dir,
        exe_dir.parent,
        home / "OneDrive" / "Documents" / "AI-Agent",
        home / "Documents" / "AI-Agent",
        home / "OneDrive" / "Desktop" / "AI-Agent",
        home / "Desktop" / "AI-Agent",
    ])

    for path in candidates:
        if (path / "nova_orchestrator.py").is_file():
            return path

    # Interactive folder-picker fallback if project moved
    try:
        import tkinter as tk
        from tkinter import filedialog
        root = tk.Tk()
        root.withdraw()
        picked = filedialog.askdirectory(title="Locate NOVA AI-Agent Folder (contains nova_orchestrator.py)")
        root.destroy()
        if picked and (Path(picked) / "nova_orchestrator.py").is_file():
            try:
                home_cfg.write_text(picked, encoding="utf-8")
            except OSError:
                pass
            return Path(picked)
    except Exception:
        pass
    return None


def main() -> int:
    nova_home = resolve_nova_home()
    if nova_home is None:
        show_error(
            "NOVA Desktop — Workspace Not Found",
            "Could not locate nova_orchestrator.py.\nPlease set NOVA_HOME or reinstall NOVA Desktop.",
        )
        return 1

    setup_marker = nova_home / "runtime" / ".setup_complete"
    force_setup = "--setup" in sys.argv
    if force_setup or not setup_marker.is_file() or not (nova_home / ".venv" / "Scripts" / "python.exe").is_file():
        try:
            from nova_setup_ui import NovaSetupWindow
            NovaSetupWindow(nova_home).run()
        except Exception:
            pass

    pyw = nova_home / ".venv" / "Scripts" / "pythonw.exe"
    py = nova_home / ".venv" / "Scripts" / "python.exe"
    python_exe = str(pyw if pyw.is_file() else (py if py.is_file() else "pythonw"))

    orchestrator = str(nova_home / "nova_orchestrator.py")
    cmd = [python_exe, orchestrator, *sys.argv[1:]]

    proc = subprocess.Popen(cmd, cwd=str(nova_home))
    return proc.wait()


if __name__ == "__main__":
    raise SystemExit(main())
