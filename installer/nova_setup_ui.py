"""
NOVA Beta 0.7.1 — Lightweight First-Run Setup & Dependency Installer UI.
Pure Python stdlib (tkinter) so it runs before any pip/npm packages are installed.
"""

from __future__ import annotations

import os
import shutil
import subprocess
import sys
import threading
import tkinter as tk
from pathlib import Path
from tkinter import messagebox, ttk
import urllib.request

OLLAMA_WINDOWS_URL = "https://ollama.com/download/OllamaSetup.exe"

MODEL_CATALOG = [
    ("qwen3:1.7b", "Core Fast Chat & Routing (Required)", 1.4, True),
    ("qwen3:8b", "Balanced Reasoning & Planning (Recommended)", 5.2, True),
    ("qwen2.5-coder:7b", "Coder Agent Specialization (Code & Debugging)", 4.7, False),
    ("llava:7b", "Vision Specialization (Screen & Image Understanding)", 4.7, False),
]


class NovaSetupWindow:
    def __init__(self, nova_home: Path, on_complete=None) -> None:
        self.nova_home = nova_home
        self.on_complete = on_complete
        self.root = tk.Tk()
        self.root.title("NOVA Beta 0.7.1 — Setup & Dependency Installer")
        self.root.geometry("720x620")
        self.root.resizable(False, False)
        self.root.configure(bg="#111318")

        self.dep_vars: dict[str, tk.BooleanVar] = {
            "venv": tk.BooleanVar(value=True),
            "playwright": tk.BooleanVar(value=True),
            "frontend": tk.BooleanVar(value=True),
            "ollama_app": tk.BooleanVar(value=True),
        }
        self.model_vars: dict[str, tk.BooleanVar] = {
            name: tk.BooleanVar(value=default) for name, _, _, default in MODEL_CATALOG
        }
        self.is_running = False
        self._build_ui()
        self._update_total_size()

    def _build_ui(self) -> None:
        header = tk.Frame(self.root, bg="#181b22", padx=20, pady=14)
        header.pack(fill="x")
        tk.Label(
            header, text="NOVA Beta 0.7.1 — Setup & Installer",
            font=("Segoe UI", 15, "bold"), fg="#f5efe6", bg="#181b22"
        ).pack(anchor="w")
        tk.Label(
            header, text="Local-First Desktop AI • Automatic Dependency & Ollama Setup",
            font=("Segoe UI", 9), fg="#c89b6e", bg="#181b22"
        ).pack(anchor="w", pady=(2, 0))

        body = tk.Frame(self.root, bg="#111318", padx=20, pady=12)
        body.pack(fill="both", expand=True)

        # Section 0: System Tools Availability Check
        tools_frame = tk.Frame(body, bg="#181b22", padx=10, pady=8)
        tools_frame.pack(fill="x", pady=(0, 10))
        tk.Label(
            tools_frame, text="System Tools Check:",
            font=("Segoe UI", 9, "bold"), fg="#e8e2d9", bg="#181b22"
        ).pack(anchor="w")

        py_ok = bool(shutil.which("py") or shutil.which("python"))
        node_ok = bool(shutil.which("node") and shutil.which("npm"))
        ollama_ok = bool(shutil.which("ollama"))
        git_ok = bool(shutil.which("git"))
        tools_summary = (
            f"Python: {'Found' if py_ok else 'Missing'}   |   "
            f"Node.js/npm: {'Found' if node_ok else 'Missing'}   |   "
            f"Ollama: {'Found' if ollama_ok else 'Will Download'}   |   "
            f"Git: {'Found' if git_ok else 'Optional'}"
        )
        tk.Label(
            tools_frame, text=tools_summary,
            font=("Segoe UI", 8.5), fg="#9ec5ab" if (py_ok and node_ok) else "#e0a96d", bg="#181b22"
        ).pack(anchor="w", pady=(2, 0))

        # Section 1: Dependencies
        tk.Label(
            body, text="1. Core Dependencies to Download & Configure",
            font=("Segoe UI", 10, "bold"), fg="#e8e2d9", bg="#111318"
        ).pack(anchor="w", pady=(0, 6))

        deps = [
            ("venv", "Python Virtual Environment (.venv) + Core Packages (FastAPI, PyWebView, PyAutoGUI/PyWinAuto, Ollama)"),
            ("playwright", "Playwright Browser Runtime (Chromium for Browser Agent)"),
            ("frontend", "Frontend UI Dependencies & Production Build (npm install + vite build)"),
            ("ollama_app", "Ollama for Windows (installed automatically if not already present)"),
        ]
        for key, label in deps:
            cb = tk.Checkbutton(
                body, text=label, variable=self.dep_vars[key],
                font=("Segoe UI", 9), fg="#cfd5df", bg="#111318",
                selectcolor="#232834", activebackground="#111318", activeforeground="#ffffff"
            )
            cb.pack(anchor="w", pady=1)

        # Section 2: Ollama Specialization
        tk.Label(
            body, text="2. Ollama Models — Do you need specialization for this?",
            font=("Segoe UI", 10, "bold"), fg="#e8e2d9", bg="#111318"
        ).pack(anchor="w", pady=(12, 4))

        for name, desc, size_gb, _ in MODEL_CATALOG:
            cb = tk.Checkbutton(
                body,
                text=f"{name}  (~{size_gb:.1f} GB) — {desc}",
                variable=self.model_vars[name],
                command=self._update_total_size,
                font=("Segoe UI", 9), fg="#cfd5df", bg="#111318",
                selectcolor="#232834", activebackground="#111318", activeforeground="#ffffff"
            )
            cb.pack(anchor="w", pady=1)

        self.total_label = tk.Label(
            body, text="", font=("Segoe UI", 9, "bold"), fg="#e0a96d", bg="#111318"
        )
        self.total_label.pack(anchor="w", pady=(6, 8))

        # Progress & Log
        self.status_label = tk.Label(
            body, text="Ready to install. You can customize above or let the Setup Agent handle everything.",
            font=("Segoe UI", 9), fg="#9aa4b2", bg="#111318"
        )
        self.status_label.pack(anchor="w")

        self.progress = ttk.Progressbar(body, mode="determinate", maximum=100)
        self.progress.pack(fill="x", pady=(6, 8))

        self.log_box = tk.Text(
            body, height=9, bg="#0b0d11", fg="#cbd5e1",
            font=("Consolas", 8.5), relief="flat", padx=8, pady=6
        )
        self.log_box.pack(fill="both", expand=True)
        self.log_box.configure(state="disabled")

        # Footer Buttons
        footer = tk.Frame(self.root, bg="#181b22", padx=20, pady=12)
        footer.pack(fill="x")

        self.agent_btn = tk.Button(
            footer, text="Let Setup Agent Handle Everything (Recommended)",
            command=self._run_agent_preset,
            bg="#c89b6e", fg="#111318", font=("Segoe UI", 9, "bold"),
            relief="flat", padx=14, pady=7, cursor="hand2"
        )
        self.agent_btn.pack(side="left")

        self.install_btn = tk.Button(
            footer, text="Install Selected",
            command=self._start_install,
            bg="#262b36", fg="#f5efe6", font=("Segoe UI", 9, "bold"),
            relief="flat", padx=14, pady=7, cursor="hand2"
        )
        self.install_btn.pack(side="left", padx=(10, 0))

        self.skip_btn = tk.Button(
            footer, text="Skip & Launch NOVA",
            command=self._finish,
            bg="#181b22", fg="#9aa4b2", font=("Segoe UI", 9),
            relief="flat", padx=10, pady=7, cursor="hand2"
        )
        self.skip_btn.pack(side="right")

    def _update_total_size(self) -> None:
        total = sum(
            size for name, _, size, _ in MODEL_CATALOG if self.model_vars[name].get()
        )
        self.total_label.configure(
            text=f"Estimated Ollama Model Download: ~{total:.1f} GB (+ ~1.5 GB for Python/Playwright/Node)"
        )

    def _log(self, msg: str) -> None:
        def _append() -> None:
            self.log_box.configure(state="normal")
            self.log_box.insert("end", msg + "\n")
            self.log_box.see("end")
            self.log_box.configure(state="disabled")
        self.root.after(0, _append)

    def _set_status(self, text: str, pct: int) -> None:
        def _upd() -> None:
            self.status_label.configure(text=text)
            self.progress["value"] = pct
        self.root.after(0, _upd)

    def _run_agent_preset(self) -> None:
        for var in self.dep_vars.values():
            var.set(True)
        for name, _, _, default in MODEL_CATALOG:
            self.model_vars[name].set(default or name == "qwen2.5-coder:7b")
        self._update_total_size()
        self._start_install()

    def _start_install(self) -> None:
        if self.is_running:
            return
        self.is_running = True
        self.agent_btn.configure(state="disabled")
        self.install_btn.configure(state="disabled")
        threading.Thread(target=self._install_worker, daemon=True).start()

    def _run_cmd(self, cmd: list[str], cwd: Path | None = None) -> int:
        self._log(f"> {' '.join(cmd)}")
        proc = subprocess.Popen(
            cmd, cwd=str(cwd or self.nova_home),
            stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True
        )
        assert proc.stdout is not None
        for line in proc.stdout:
            line = line.rstrip()
            if line:
                self._log(f"  {line}")
        return proc.wait()

    def _install_worker(self) -> None:
        try:
            py_venv = self.nova_home / ".venv" / "Scripts" / "python.exe"
            if self.dep_vars["venv"].get():
                self._set_status("Setting up Python virtual environment & packages...", 15)
                if not py_venv.is_file():
                    self._run_cmd([sys.executable if not getattr(sys, "frozen", False) else "py", "-3", "-m", "venv", ".venv"])
                if py_venv.is_file():
                    self._run_cmd([str(py_venv), "-m", "pip", "install", "--upgrade", "pip"])
                    self._run_cmd([str(py_venv), "-m", "pip", "install", "-r", "requirements.txt"])

            if self.dep_vars["playwright"].get() and py_venv.is_file():
                self._set_status("Installing Playwright Chromium browser...", 40)
                self._run_cmd([str(py_venv), "-m", "playwright", "install", "chromium"])

            if self.dep_vars["frontend"].get():
                self._set_status("Installing & building Frontend UI...", 60)
                npm = shutil.which("npm") or "npm.cmd"
                fe_dir = self.nova_home / "frontend"
                if (fe_dir / "package.json").is_file():
                    self._run_cmd([npm, "install"], cwd=fe_dir)
                    self._run_cmd([npm, "run", "build"], cwd=fe_dir)

            if self.dep_vars["ollama_app"].get() and not shutil.which("ollama"):
                self._set_status("Downloading Ollama for Windows...", 75)
                setup_exe = Path(os.environ.get("TEMP", ".")) / "OllamaSetup.exe"
                self._log(f"Downloading {OLLAMA_WINDOWS_URL} -> {setup_exe}")
                urllib.request.urlretrieve(OLLAMA_WINDOWS_URL, setup_exe)
                self._run_cmd([str(setup_exe), "/SILENT"])

            selected_models = [n for n, _, _, _ in MODEL_CATALOG if self.model_vars[n].get()]
            if selected_models and shutil.which("ollama"):
                for idx, model in enumerate(selected_models):
                    pct = 80 + int((idx / max(len(selected_models), 1)) * 18)
                    self._set_status(f"Pulling Ollama model: {model}...", pct)
                    self._run_cmd(["ollama", "pull", model])

            (self.nova_home / "runtime").mkdir(parents=True, exist_ok=True)
            (self.nova_home / "runtime" / ".setup_complete").write_text("0.7.1-beta", encoding="utf-8")
            self._set_status("Setup complete! Launching NOVA Desktop...", 100)
            self.root.after(800, self._finish)
        except Exception as exc:
            self._log(f"[ERROR] {exc}")
            self._set_status("Setup encountered an error. Check log above.", 0)
            self.root.after(0, lambda: messagebox.showerror("NOVA Setup Error", str(exc)))
        finally:
            self.is_running = False

    def _finish(self) -> None:
        self.root.destroy()
        if self.on_complete:
            self.on_complete()

    def run(self) -> None:
        self.root.mainloop()
