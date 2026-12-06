"""
NOVA Desktop Companion & Floating Launcher
------------------------------------------
A persistent, lightweight desktop companion for the NOVA AI Assistant.
Features:
- Transparent, borderless desktop pet/widget with the official NOVA logo.
- Living animations: idle floating, breathing halo, hover reactions, state-reactive animations (idle, thinking, working, success, error).
- Draggable with position memory saved to nova_desktop_config.json.
- Global keyboard shortcut (ALT + SPACE by default) using Win32 RegisterHotKey.
- Interactive launcher: Left-click toggles the NOVA AI Desktop Chat interface.
- Right-click context menu (Open Chat, Open Full Workspace, Always-on-top, Reset Position, Exit).
- Live agent state synchronization with http://127.0.0.1:8000/api/status.
"""

from __future__ import annotations

import ctypes
from ctypes import wintypes
import json
import math
import os
import subprocess
import sys
import threading
import time
import urllib.request
import webbrowser
from pathlib import Path
import tkinter as tk
from PIL import Image, ImageTk, ImageDraw, ImageFont

# =====================================================================
# PATHS & CONFIGURATION
# =====================================================================

PROJECT_DIR = Path(__file__).resolve().parent
CONFIG_FILE = PROJECT_DIR / "nova_desktop_config.json"
LOGO_FILE = PROJECT_DIR / "frontend" / "src" / "assets" / "nova-logo.png"

BACKEND_URL = "http://127.0.0.1:8000"


def _resolve_companion_frontend_url() -> str:
    explicit = os.environ.get("NOVA_FRONTEND_URL", "").strip()
    if explicit:
        return explicit.rstrip("/")
    import socket
    try:
        with socket.create_connection(("127.0.0.1", 5173), timeout=0.25):
            return "http://127.0.0.1:5173"
    except OSError:
        pass
    if (PROJECT_DIR / "frontend" / "dist" / "index.html").is_file():
        return "http://127.0.0.1:8000"
    return "http://127.0.0.1:5173"


FRONTEND_DESKTOP_URL = _resolve_companion_frontend_url()
FRONTEND_WORKSPACE_URL = FRONTEND_DESKTOP_URL

TRANS_COLOR = "#010101"
SIZE_PRESETS = {
    "dot": (24, 34),
    "tiny": (42, 58),
    "small": (56, 72),
    "medium": (72, 88),
    "large": (92, 112),
}
DEFAULT_SIZE_PRESET = "small"
AVATAR_LABELS = {
    "logo": "NOVA Logo",
    "capybara": "Capybara Pet",
    "fox": "Shiba / Fox Pet",
    "cat": "Mochi Cat Pet",
    "robot": "NOVA Mini Bot",
}
THEME_ACCENTS = {
    "sage": "#58776c",
    "ocean": "#386f9f",
    "violet": "#7055a5",
    "rose": "#a95770",
    "amber": "#a9772f",
    "teal": "#247e7b",
    "graphite": "#536575",
    "bronze": "#a68b64",
    "solar": "#f59e0b",
}
COMPANION_SIZE, CANVAS_SIZE = SIZE_PRESETS[DEFAULT_SIZE_PRESET]

MOD_ALT = 0x0001
MOD_CONTROL = 0x0002
MOD_SHIFT = 0x0004
MOD_WIN = 0x0008
VK_SPACE = 0x20
WM_HOTKEY = 0x0312

user32 = ctypes.windll.user32
kernel32 = ctypes.windll.kernel32

# =====================================================================
# CONFIG MANAGER
# =====================================================================

def load_config() -> dict:
    defaults = {
        "x": None,
        "y": None,
        "always_on_top": True,
        "hotkey": "Alt+Space",
        "size_preset": DEFAULT_SIZE_PRESET,
        "avatar": "logo",
        "theme": "dark",
        "accent": "bronze"
    }
    if CONFIG_FILE.is_file():
        try:
            with open(CONFIG_FILE, "r", encoding="utf-8") as f:
                data = json.load(f)
                defaults.update(data)
        except Exception:
            pass
    return defaults


def save_config(cfg: dict):
    try:
        with open(CONFIG_FILE, "w", encoding="utf-8") as f:
            json.dump(cfg, f, indent=2)
    except Exception:
        pass


# =====================================================================
# BROWSER / EDGE LAUNCHER FOR STANDALONE DESKTOP CHAT WINDOW
# =====================================================================

def find_browser_engine() -> Path | None:
    candidates = [
        Path(os.environ.get("PROGRAMFILES(X86)", "")) / "Microsoft" / "Edge" / "Application" / "msedge.exe",
        Path(os.environ.get("PROGRAMFILES", "")) / "Microsoft" / "Edge" / "Application" / "msedge.exe",
        Path(os.environ.get("LOCALAPPDATA", "")) / "Microsoft" / "Edge" / "Application" / "msedge.exe",
        Path(os.environ.get("LOCALAPPDATA", "")) / "BraveSoftware" / "Brave-Browser" / "Application" / "brave.exe",
        Path(os.environ.get("PROGRAMFILES", "")) / "BraveSoftware" / "Brave-Browser" / "Application" / "brave.exe",
        Path(os.environ.get("PROGRAMFILES", "")) / "Google" / "Chrome" / "Application" / "chrome.exe",
        Path(os.environ.get("PROGRAMFILES(X86)", "")) / "Google" / "Chrome" / "Application" / "chrome.exe",
        Path(os.environ.get("LOCALAPPDATA", "")) / "Google" / "Chrome" / "Application" / "chrome.exe",
    ]
    for path in candidates:
        if path.is_file():
            return path
    return None


# =====================================================================
# DESKTOP COMPANION CLASS
# =====================================================================

class NovaCompanion:
    def __init__(self, root: tk.Tk):
        self.root = root
        self.config = load_config()
        self.state = "idle"  # idle, thinking, working, success, error
        self.hover = False
        self.pressed = False
        self.dragging = False
        self.drag_start_x = 0
        self.drag_start_y = 0
        self.initial_win_x = 0
        self.initial_win_y = 0
        self.anim_tick = 0
        self.chat_process = None
        self.chat_hwnd = None
        self.hotkey_thread = None
        self.hotkey_running = True

        # Size & Avatar settings
        preset = self.config.get("size_preset", DEFAULT_SIZE_PRESET)
        if preset not in SIZE_PRESETS:
            preset = DEFAULT_SIZE_PRESET
        self.size_preset = preset
        self.companion_size, self.canvas_size = SIZE_PRESETS[self.size_preset]
        self.pill_width = max(168, self.canvas_size + 114)
        self.status_detail = ""

        avatar = self.config.get("avatar", "logo")
        self.avatar = avatar if avatar in AVATAR_LABELS else "logo"

        # Setup frameless transparent window
        self.root.overrideredirect(True)
        self.root.config(bg=TRANS_COLOR)
        self.root.wm_attributes("-transparentcolor", TRANS_COLOR)
        if self.config.get("always_on_top", True):
            self.root.wm_attributes("-topmost", True)

        # Positioning
        screen_w = self.root.winfo_screenwidth()
        screen_h = self.root.winfo_screenheight()
        default_x = screen_w - self.pill_width - 24
        default_y = screen_h - self.canvas_size - 68

        saved_x = self.config.get("x")
        saved_y = self.config.get("y")
        self.x = saved_x if saved_x is not None and 0 <= saved_x < screen_w else default_x
        self.y = saved_y if saved_y is not None and 0 <= saved_y < screen_h else default_y

        self.root.geometry(f"{self.pill_width}x{self.canvas_size}+{self.x}+{self.y}")

        # Canvas for animated rendering
        self.canvas = tk.Canvas(
            self.root,
            width=self.pill_width,
            height=self.canvas_size,
            bg=TRANS_COLOR,
            highlightthickness=0,
            cursor="hand2"
        )
        self.canvas.pack(fill="both", expand=True)

        # Load logo asset
        self.raw_logo = None
        if LOGO_FILE.is_file():
            try:
                self.raw_logo = Image.open(LOGO_FILE).convert("RGBA")
            except Exception as e:
                print(f"[NOVA Companion] Warning loading logo: {e}")

        # Bindings
        self.canvas.bind("<Button-1>", self.on_mouse_down)
        self.canvas.bind("<B1-Motion>", self.on_mouse_drag)
        self.canvas.bind("<ButtonRelease-1>", self.on_mouse_up)
        self.canvas.bind("<Button-3>", self.show_context_menu)
        self.canvas.bind("<Enter>", self.on_enter)
        self.canvas.bind("<Leave>", self.on_leave)

        # Context Menu
        self.size_var = tk.StringVar(value=self.size_preset)
        self.avatar_var = tk.StringVar(value=self.avatar)

        self.menu = tk.Menu(self.root, tearoff=0, bg="#1a1a1a", fg="#f0f0f0", activebackground="#2e2e2e", activeforeground="#ffffff")
        self.menu.add_command(label="💬  Open NOVA Chat (Alt+Space)", command=self.toggle_chat)
        self.menu.add_command(label="🌐  Open Full Workspace", command=self.open_full_workspace)
        self.menu.add_separator()

        avatar_menu = tk.Menu(self.menu, tearoff=0, bg="#1a1a1a", fg="#f0f0f0", activebackground="#2e2e2e", activeforeground="#ffffff")
        for key, label in AVATAR_LABELS.items():
            avatar_menu.add_radiobutton(
                label=label,
                variable=self.avatar_var,
                value=key,
                command=lambda k=key: self.set_avatar(k),
            )
        self.menu.add_cascade(label="🐾  Companion", menu=avatar_menu)

        size_menu = tk.Menu(self.menu, tearoff=0, bg="#1a1a1a", fg="#f0f0f0", activebackground="#2e2e2e", activeforeground="#ffffff")
        for key, (sz, _) in SIZE_PRESETS.items():
            size_menu.add_radiobutton(
                label=f"{key.capitalize()} ({sz}px)",
                variable=self.size_var,
                value=key,
                command=lambda k=key: self.set_size_preset(k),
            )
        self.menu.add_cascade(label="📐  Size", menu=size_menu)

        self.menu.add_separator()
        self.menu.add_command(label="📌  Toggle Always On Top", command=self.toggle_always_on_top)
        self.menu.add_command(label="🔄  Reset Position", command=self.reset_position)
        self.menu.add_separator()
        self.menu.add_command(label="❌  Exit Companion", command=self.exit_companion)

        # Start background services
        self._config_mtime = CONFIG_FILE.stat().st_mtime if CONFIG_FILE.is_file() else 0.0
        self.popup_win = None
        self.bubble_win = None
        self.start_hotkey_listener()
        self.start_agent_status_polling()
        self.root.after(600, self._poll_config_changes)
        self.root.after(2000, self._poll_proactive_notifications)

        # Start animation loop
        self.update_animation()

    def _poll_config_changes(self):
        try:
            if CONFIG_FILE.is_file():
                mtime = CONFIG_FILE.stat().st_mtime
                if mtime != self._config_mtime:
                    self._config_mtime = mtime
                    new_cfg = load_config()
                    self.config.update(new_cfg)
                    preset = new_cfg.get("size_preset", DEFAULT_SIZE_PRESET)
                    if preset in SIZE_PRESETS and preset != self.size_preset:
                        self.size_preset = preset
                        self.companion_size, self.canvas_size = SIZE_PRESETS[preset]
                        self.pill_width = max(168, self.canvas_size + 114)
                        self.size_var.set(preset)
                        self.canvas.config(width=self.pill_width, height=self.canvas_size)
                        self.root.geometry(f"{self.pill_width}x{self.canvas_size}+{self.root.winfo_x()}+{self.root.winfo_y()}")
                    avatar = new_cfg.get("avatar", "logo")
                    if avatar in AVATAR_LABELS and avatar != self.avatar:
                        self.avatar = avatar
                        self.avatar_var.set(avatar)
                    aot = bool(new_cfg.get("always_on_top", True))
                    self.root.wm_attributes("-topmost", aot)
        except Exception:
            pass
        self.root.after(600, self._poll_config_changes)

    def set_size_preset(self, preset: str):
        if preset not in SIZE_PRESETS:
            return
        self.size_preset = preset
        self.companion_size, self.canvas_size = SIZE_PRESETS[preset]
        self.pill_width = max(168, self.canvas_size + 114)
        self.size_var.set(preset)
        self.config["size_preset"] = preset
        save_config(self.config)
        self.canvas.config(width=self.pill_width, height=self.canvas_size)
        self.root.geometry(f"{self.pill_width}x{self.canvas_size}+{self.root.winfo_x()}+{self.root.winfo_y()}")

    def set_avatar(self, avatar: str):
        if avatar not in AVATAR_LABELS:
            return
        self.avatar = avatar
        self.avatar_var.set(avatar)
        self.config["avatar"] = avatar
        save_config(self.config)

    # -----------------------------------------------------------------
    # PET & ROBOT RENDERERS (4x SUPERSAMPLED, PURE TRANSPARENT BACKGROUND)
    # -----------------------------------------------------------------
    def _draw_capybara_pet(self, draw: ImageDraw.ImageDraw, cx: float, cy: float, size: float, t: float, blink: bool):
        s = size / 64.0
        wiggle = math.sin(t * 5.0) * 1.4 * s
        step = math.sin(t * (9.5 if self.state in ("thinking", "working") else 3.5)) * 2.4 * s

        # Back & front paws (walking-in-place)
        paw_col = (108, 78, 44, 255)
        draw.rounded_rectangle([cx - 19*s, cy + 10*s + step*0.5, cx - 10*s, cy + 21*s + step*0.5], radius=int(4*s), fill=paw_col)
        draw.rounded_rectangle([cx + 7*s, cy + 10*s - step*0.5, cx + 16*s, cy + 21*s - step*0.5], radius=int(4*s), fill=paw_col)

        # Plump NOVA-bronze body + subtle belly highlight
        draw.ellipse([cx - 23*s, cy - 9*s, cx + 20*s, cy + 18*s], fill=(166, 139, 100, 255), outline=(92, 68, 40, 255), width=max(1, int(1.4*s)))
        draw.ellipse([cx - 15*s, cy - 2*s, cx + 10*s, cy + 14*s], fill=(184, 156, 116, 255))

        # Cute rounded capybara head
        hx, hy = cx + 6*s, cy - 8*s
        draw.ellipse([hx - 15*s, hy - 13*s, hx + 17*s, hy + 13*s], fill=(176, 147, 106, 255), outline=(92, 68, 40, 255), width=max(1, int(1.3*s)))

        # Ears with inner ear detail
        draw.ellipse([hx - 12*s, hy - 16*s + wiggle*0.4, hx - 4*s, hy - 8*s + wiggle*0.4], fill=(116, 86, 52, 255))
        draw.ellipse([hx + 1*s, hy - 16*s - wiggle*0.4, hx + 9*s, hy - 8*s - wiggle*0.4], fill=(116, 86, 52, 255))

        # Signature cute yuzu/orange fruit resting on head
        draw.ellipse([hx - 5*s, hy - 19*s, hx + 4*s, hy - 11*s], fill=(242, 158, 56, 255), outline=(170, 96, 24, 255), width=max(1, int(1.0*s)))
        draw.ellipse([hx - 1*s, hy - 22*s, hx + 3*s, hy - 18*s], fill=(98, 168, 76, 255))

        # Chocolate snout + nose + rosy cheek
        draw.ellipse([hx + 3*s, hy - 2*s, hx + 18*s, hy + 10*s], fill=(92, 68, 42, 255))
        draw.ellipse([hx + 12*s, hy + 1*s, hx + 16*s, hy + 4.5*s], fill=(40, 28, 16, 255))
        draw.ellipse([hx - 2*s, hy + 2*s, hx + 3*s, hy + 6*s], fill=(235, 148, 138, 255))

        # Blinking eyes
        eye_y = hy - 3*s
        if blink:
            draw.line([hx - 5*s, eye_y, hx - 0.5*s, eye_y], fill=(35, 25, 15, 255), width=max(1, int(2.2*s)))
            draw.line([hx + 5*s, eye_y, hx + 9.5*s, eye_y], fill=(35, 25, 15, 255), width=max(1, int(2.2*s)))
        else:
            draw.ellipse([hx - 5*s, eye_y - 2.2*s, hx - 0.5*s, eye_y + 2.2*s], fill=(35, 25, 15, 255))
            draw.ellipse([hx + 5*s, eye_y - 2.2*s, hx + 9.5*s, eye_y + 2.2*s], fill=(35, 25, 15, 255))

    def _draw_robot_pet(self, draw: ImageDraw.ImageDraw, cx: float, cy: float, size: float, t: float, blink: bool):
        s = size / 64.0
        ant_bob = math.sin(t * 6.0) * 2.0 * s
        arm_wave = math.sin(t * (8.0 if self.state in ("thinking", "working") else 3.2)) * 3.0 * s

        # Cute waving side arms
        draw.rounded_rectangle([cx - 25*s, cy - 3*s + arm_wave*0.5, cx - 18*s, cy + 7*s + arm_wave*0.5], radius=int(3*s), fill=(166, 139, 100, 255))
        draw.rounded_rectangle([cx + 18*s, cy - 3*s - arm_wave*0.5, cx + 25*s, cy + 7*s - arm_wave*0.5], radius=int(3*s), fill=(166, 139, 100, 255))

        # Antenna stem + glowing orb
        draw.line([cx, cy - 18*s, cx, cy - 26*s + ant_bob], fill=(200, 204, 214, 255), width=max(1, int(2.2*s)))
        orb_col = (166, 139, 100, 255) if self.state == "working" else ((100, 220, 255, 255) if self.state == "thinking" else (245, 215, 158, 255))
        draw.ellipse([cx - 4*s, cy - 30*s + ant_bob, cx + 4*s, cy - 22*s + ant_bob], fill=orb_col)

        # Rounded bot chassis
        draw.rounded_rectangle([cx - 20*s, cy - 18*s, cx + 20*s, cy + 16*s], radius=int(12*s), fill=(44, 48, 56, 255), outline=(166, 139, 100, 255), width=max(1, int(2.0*s)))

        # Visor screen
        draw.rounded_rectangle([cx - 14*s, cy - 11*s, cx + 14*s, cy + 6*s], radius=int(6*s), fill=(16, 19, 24, 255))
        eye_col = (120, 225, 255, 255) if self.state == "thinking" else (242, 204, 142, 255)
        if blink:
            draw.line([cx - 9*s, cy - 3*s, cx - 3*s, cy - 3*s], fill=eye_col, width=max(1, int(2.2*s)))
            draw.line([cx + 3*s, cy - 3*s, cx + 9*s, cy - 3*s], fill=eye_col, width=max(1, int(2.2*s)))
        else:
            draw.ellipse([cx - 9.5*s, cy - 6.5*s, cx - 3*s, cy], fill=eye_col)
            draw.ellipse([cx + 3*s, cy - 6.5*s, cx + 9.5*s, cy], fill=eye_col)
            draw.arc([cx - 5*s, cy - 1*s, cx + 5*s, cy + 5*s], start=15, end=165, fill=eye_col, width=max(1, int(1.6*s)))

        # Crisp bottom hover pad
        thruster_w = (7 + 2 * math.sin(t * 10.0)) * s
        draw.rounded_rectangle([cx - thruster_w, cy + 16*s, cx + thruster_w, cy + 20*s], radius=int(2*s), fill=(166, 139, 100, 255))

    def _draw_fox_pet(self, draw: ImageDraw.ImageDraw, cx: float, cy: float, size: float, t: float, blink: bool):
        s = size / 64.0
        wag = math.sin(t * (9.5 if self.state in ("thinking", "working") else 4.5)) * 4.0 * s

        # Bushy wagging tail with cream tip
        draw.ellipse([cx - 25*s, cy + 1*s + wag*0.45, cx - 7*s, cy + 16*s + wag*0.45], fill=(224, 128, 52, 255), outline=(142, 74, 24, 255), width=max(1, int(1.2*s)))
        draw.ellipse([cx - 25*s, cy + 3*s + wag*0.45, cx - 17*s, cy + 12*s + wag*0.45], fill=(252, 245, 232, 255))

        # Cute body + fluffy cream chest
        draw.ellipse([cx - 14*s, cy - 2*s, cx + 14*s, cy + 20*s], fill=(224, 128, 52, 255), outline=(142, 74, 24, 255), width=max(1, int(1.2*s)))
        draw.ellipse([cx - 8*s, cy + 4*s, cx + 8*s, cy + 18*s], fill=(252, 245, 232, 255))

        # Pointed ears + inner ear
        draw.polygon([(cx - 16*s, cy - 7*s), (cx - 19*s, cy - 24*s), (cx - 4*s, cy - 14*s)], fill=(208, 112, 42, 255))
        draw.polygon([(cx + 16*s, cy - 7*s), (cx + 19*s, cy - 24*s), (cx + 4*s, cy - 14*s)], fill=(208, 112, 42, 255))
        draw.polygon([(cx - 14*s, cy - 10*s), (cx - 16*s, cy - 20*s), (cx - 7*s, cy - 13*s)], fill=(248, 206, 198, 255))
        draw.polygon([(cx + 14*s, cy - 10*s), (cx + 16*s, cy - 20*s), (cx + 7*s, cy - 13*s)], fill=(248, 206, 198, 255))

        # Head + cream cheeks + rosy blush
        draw.ellipse([cx - 17*s, cy - 17*s, cx + 17*s, cy + 8*s], fill=(232, 138, 60, 255), outline=(142, 74, 24, 255), width=max(1, int(1.2*s)))
        draw.ellipse([cx - 14*s, cy - 4*s, cx + 14*s, cy + 8*s], fill=(252, 245, 232, 255))
        draw.ellipse([cx - 12*s, cy - 2*s, cx - 7*s, cy + 2*s], fill=(245, 160, 152, 255))
        draw.ellipse([cx + 7*s, cy - 2*s, cx + 12*s, cy + 2*s], fill=(245, 160, 152, 255))

        # Nose + eyes
        draw.ellipse([cx - 2.6*s, cy - 1*s, cx + 2.6*s, cy + 3.2*s], fill=(38, 26, 18, 255))
        if blink:
            draw.line([cx - 9*s, cy - 6*s, cx - 4*s, cy - 6*s], fill=(38, 26, 18, 255), width=max(1, int(2.2*s)))
            draw.line([cx + 4*s, cy - 6*s, cx + 9*s, cy - 6*s], fill=(38, 26, 18, 255), width=max(1, int(2.2*s)))
        else:
            draw.ellipse([cx - 9.5*s, cy - 8.5*s, cx - 4*s, cy - 3*s], fill=(38, 26, 18, 255))
            draw.ellipse([cx + 4*s, cy - 8.5*s, cx + 9.5*s, cy - 3*s], fill=(38, 26, 18, 255))
            # Eye shine
            draw.ellipse([cx - 8*s, cy - 7.5*s, cx - 6*s, cy - 5.5*s], fill=(255, 255, 255, 255))
            draw.ellipse([cx + 5.5*s, cy - 7.5*s, cx + 7.5*s, cy - 5.5*s], fill=(255, 255, 255, 255))

    def _draw_cat_pet(self, draw: ImageDraw.ImageDraw, cx: float, cy: float, size: float, t: float, blink: bool):
        s = size / 64.0
        swish = math.sin(t * (8.0 if self.state in ("thinking", "working") else 3.8)) * 3.5 * s

        # Swishing tail
        draw.arc([cx - 25*s, cy + 2*s + swish*0.4, cx - 8*s, cy + 20*s + swish*0.4], start=110, end=290, fill=(166, 139, 100, 255), width=max(2, int(4.5*s)))

        # Mochi cream body
        draw.ellipse([cx - 15*s, cy - 1*s, cx + 15*s, cy + 20*s], fill=(248, 244, 236, 255), outline=(148, 128, 102, 255), width=max(1, int(1.2*s)))

        # Kitty ears (warm bronze outer, blush pink inner)
        draw.polygon([(cx - 16*s, cy - 7*s), (cx - 17*s, cy - 24*s), (cx - 4*s, cy - 14*s)], fill=(166, 139, 100, 255))
        draw.polygon([(cx + 16*s, cy - 7*s), (cx + 17*s, cy - 24*s), (cx + 4*s, cy - 14*s)], fill=(166, 139, 100, 255))
        draw.polygon([(cx - 14*s, cy - 10*s), (cx - 15*s, cy - 20*s), (cx - 7*s, cy - 13*s)], fill=(246, 188, 196, 255))
        draw.polygon([(cx + 14*s, cy - 10*s), (cx + 15*s, cy - 20*s), (cx + 7*s, cy - 13*s)], fill=(246, 188, 196, 255))

        # Round mochi head
        draw.ellipse([cx - 17*s, cy - 17*s, cx + 17*s, cy + 8*s], fill=(252, 248, 240, 255), outline=(148, 128, 102, 255), width=max(1, int(1.2*s)))

        # Forehead bronze patch
        draw.ellipse([cx - 7*s, cy - 16*s, cx + 7*s, cy - 11*s], fill=(166, 139, 100, 255))

        # Rosy cheeks & whiskers
        draw.ellipse([cx - 13*s, cy - 2*s, cx - 8*s, cy + 2*s], fill=(246, 174, 180, 255))
        draw.ellipse([cx + 8*s, cy - 2*s, cx + 13*s, cy + 2*s], fill=(246, 174, 180, 255))
        for wy in (-2*s, 1*s):
            draw.line([cx - 20*s, cy + wy, cx - 12*s, cy + wy], fill=(132, 114, 92, 255), width=max(1, int(1.1*s)))
            draw.line([cx + 12*s, cy + wy, cx + 20*s, cy + wy], fill=(132, 114, 92, 255), width=max(1, int(1.1*s)))

        # Tiny pink nose + :3 smile
        draw.ellipse([cx - 2*s, cy - 2*s, cx + 2*s, cy + 1*s], fill=(235, 138, 150, 255))
        draw.arc([cx - 4*s, cy, cx, cy + 3.5*s], start=0, end=180, fill=(64, 52, 42, 255), width=max(1, int(1.3*s)))
        draw.arc([cx, cy, cx + 4*s, cy + 3.5*s], start=0, end=180, fill=(64, 52, 42, 255), width=max(1, int(1.3*s)))

        # Blinking eyes
        if blink:
            draw.line([cx - 9.5*s, cy - 6*s, cx - 4.5*s, cy - 6*s], fill=(42, 34, 28, 255), width=max(1, int(2.2*s)))
            draw.line([cx + 4.5*s, cy - 6*s, cx + 9.5*s, cy - 6*s], fill=(42, 34, 28, 255), width=max(1, int(2.2*s)))
        else:
            draw.ellipse([cx - 9.5*s, cy - 8.5*s, cx - 4*s, cy - 3*s], fill=(42, 34, 28, 255))
            draw.ellipse([cx + 4*s, cy - 8.5*s, cx + 9.5*s, cy - 3*s], fill=(42, 34, 28, 255))
            draw.ellipse([cx - 8*s, cy - 7.5*s, cx - 6*s, cy - 5.5*s], fill=(255, 255, 255, 255))
            draw.ellipse([cx + 5.5*s, cy - 7.5*s, cx + 7.5*s, cy - 5.5*s], fill=(255, 255, 255, 255))

    # -----------------------------------------------------------------
    # ANIMATION ENGINE
    # -----------------------------------------------------------------
    def update_animation(self):
        self.anim_tick += 1
        t = self.anim_tick * 0.05  # ~30 fps elapsed
        is_pet = self.avatar != "logo"

        # Cute floating/bouncing animation ONLY for pets/robots, NOT for logos
        if is_pet:
            float_amplitude = 2.8 if self.state == "idle" else (5.0 if self.state == "success" else 3.8)
            float_speed = 2.4 if self.state == "idle" else 5.0
            float_y = math.sin(t * float_speed) * float_amplitude
        else:
            float_y = 0.0

        # Fast-path idle cache for stationary logo (cuts idle CPU by >95%)
        static_key = (
            self.avatar,
            self.state,
            self.hover,
            self.pressed,
            self.companion_size,
            str(self.config.get("theme", "dark")),
            str(self.config.get("accent", "bronze")),
        )
        if not is_pet and self.state == "idle" and getattr(self, "_last_static_key", None) == static_key:
            self.root.after(120, self.update_animation)
            return
        self._last_static_key = static_key if (not is_pet and self.state == "idle") else None

        # Determine dimensions
        base_size = self.companion_size
        if self.hover:
            base_size += 4
        if self.pressed:
            base_size -= 3

        # Render at 4x supersampling on transparent RGBA, then threshold alpha for pure colorkey (zero black ball!)
        ss = 4
        hi_w = self.pill_width * ss
        hi_h = self.canvas_size * ss
        hi_img = Image.new("RGBA", (hi_w, hi_h), (0, 0, 0, 0))
        draw = ImageDraw.Draw(hi_img)

        # Draw Frosted/Dark-Glass Mini Bar Pill
        is_light = str(self.config.get("theme", "dark")).lower() == "light"
        accent_hex = THEME_ACCENTS.get(self.config.get("accent", "bronze"), "#a68b64").lstrip("#")
        ar, ag, ab = tuple(int(accent_hex[i:i+2], 16) for i in (0, 2, 4))

        pill_pad_y = max(6, int((self.canvas_size - self.companion_size) * 0.45)) * ss
        pill_x0 = 4 * ss
        pill_y0 = pill_pad_y
        pill_x1 = hi_w - 4 * ss
        pill_y1 = hi_h - pill_pad_y
        pill_r = (pill_y1 - pill_y0) / 2.0

        pill_bg = (244, 242, 236, 255) if is_light else (20, 21, 25, 255)
        if self.state in ("thinking", "working"):
            pulse = 0.55 + 0.45 * math.sin(t * 5.0)
            border_col = (
                int(ar + (224 - ar) * pulse),
                int(ag + (155 - ag) * pulse),
                int(ab + (230 - ab) * pulse),
                255,
            )
        elif self.hover:
            border_col = (ar, ag, ab, 255)
        else:
            border_col = (0, 0, 0, 38) if is_light else (255, 255, 255, 42)

        draw.rounded_rectangle(
            [pill_x0, pill_y0, pill_x1, pill_y1],
            radius=pill_r,
            fill=pill_bg,
            outline=border_col,
            width=max(1, int(1.5 * ss)),
        )

        # Anchor NOVA icon/pet on the left side of the mini bar
        icon_size = max(24, int(self.companion_size * 0.78))
        center_x = pill_x0 + pill_r + 2 * ss
        center_y = (self.canvas_size / 2.0 + float_y * 0.45) * ss

        blink = (self.anim_tick % 105) in (0, 1, 2)
        if self.avatar == "capybara":
            self._draw_capybara_pet(draw, center_x, center_y, icon_size * ss, t, blink)
        elif self.avatar == "robot":
            self._draw_robot_pet(draw, center_x, center_y, icon_size * ss, t, blink)
        elif self.avatar == "fox":
            self._draw_fox_pet(draw, center_x, center_y, icon_size * ss, t, blink)
        elif self.avatar == "cat":
            self._draw_cat_pet(draw, center_x, center_y, icon_size * ss, t, blink)
        elif self.raw_logo:
            logo_px = icon_size * ss
            cache = getattr(self, "_logo_cache", {})
            if logo_px not in cache:
                cache[logo_px] = self.raw_logo.resize((logo_px, logo_px), Image.Resampling.LANCZOS)
                self._logo_cache = cache
            scaled_logo = cache[logo_px]
            paste_x = int(center_x - logo_px / 2)
            paste_y = int(center_y - logo_px / 2)
            hi_img.paste(scaled_logo, (paste_x, paste_y), scaled_logo)
        else:
            ring_r = (icon_size / 2 - 3) * ss
            draw.arc(
                [center_x - ring_r, center_y - ring_r, center_x + ring_r, center_y + ring_r],
                start=35, end=325, fill=(32, 32, 32, 255) if is_light else (245, 245, 245, 255), width=3 * ss
            )

        # Live status dot + crisp label inside the mini bar
        dot_x = center_x + (icon_size * 0.56) * ss + 8 * ss
        dot_y = hi_h / 2.0
        dot_r = 3.6 * ss
        dot_col = (
            (100, 215, 255, 255) if self.state == "thinking"
            else (224, 155, 230, 255) if self.state == "working"
            else (72, 224, 148, 255) if self.state == "success"
            else (242, 92, 92, 255) if self.state == "error"
            else (96, 212, 148, 255)
        )
        draw.ellipse([dot_x - dot_r, dot_y - dot_r, dot_x + dot_r, dot_y + dot_r], fill=dot_col)

        status_label = (
            "Thinking…" if self.state == "thinking"
            else "Working…" if self.state == "working"
            else "Done" if self.state == "success"
            else "Error" if self.state == "error"
            else "NOVA Ready"
        )
        font_key = (self.state != "idle", int(12.5 * ss))
        fcache = getattr(self, "_font_cache", {})
        if font_key not in fcache:
            try:
                font_path = "C:/Windows/Fonts/segoeuib.ttf" if font_key[0] else "C:/Windows/Fonts/segoeui.ttf"
                fcache[font_key] = ImageFont.truetype(font_path, font_key[1])
            except Exception:
                fcache[font_key] = ImageFont.load_default()
            self._font_cache = fcache
        font = fcache[font_key]
        text_col = (24, 24, 27, 255) if is_light else (244, 244, 245, 255)
        draw.text((dot_x + 9 * ss, dot_y), status_label, fill=text_col, font=font, anchor="lm")

        # Downsample cleanly and convert to binary colorkey transparency (eliminates any dark fringe/ball)
        frame_img = hi_img.resize((self.pill_width, self.canvas_size), Image.Resampling.LANCZOS)
        r, g, b, a = frame_img.split()
        mask = a.point(lambda p: 255 if p >= 115 else 0)

        final_img = Image.new("RGB", (self.pill_width, self.canvas_size), (1, 1, 1))
        final_img.paste(frame_img.convert("RGB"), (0, 0), mask)

        self.tk_frame = ImageTk.PhotoImage(final_img)
        self.canvas.delete("all")
        self.canvas.create_image(0, 0, anchor="nw", image=self.tk_frame)

        # Schedule next frame (33 ms = ~30 FPS, smooth & low CPU)
        self.root.after(33, self.update_animation)

    # -----------------------------------------------------------------
    # MOUSE & DRAGGING
    # -----------------------------------------------------------------
    def on_enter(self, _):
        self.hover = True

    def on_leave(self, _):
        self.hover = False

    def on_mouse_down(self, event):
        self.pressed = True
        self.dragging = False
        self.drag_start_x = event.x_root
        self.drag_start_y = event.y_root
        self.initial_win_x = self.root.winfo_x()
        self.initial_win_y = self.root.winfo_y()

    def on_mouse_drag(self, event):
        dx = event.x_root - self.drag_start_x
        dy = event.y_root - self.drag_start_y
        if abs(dx) > 3 or abs(dy) > 3:
            self.dragging = True
            new_x = self.initial_win_x + dx
            new_y = self.initial_win_y + dy
            self.root.geometry(f"+{new_x}+{new_y}")

    def on_mouse_up(self, _):
        self.pressed = False
        if self.dragging:
            self.dragging = False
            self.x = self.root.winfo_x()
            self.y = self.root.winfo_y()
            self.config["x"] = self.x
            self.config["y"] = self.y
            save_config(self.config)
        else:
            # Clean click -> Toggle Chat
            self.toggle_chat()

    def _get_menu_palette(self) -> dict:
        theme = self.config.get("theme", "dark")
        accent_key = self.config.get("accent", "bronze")
        accent = THEME_ACCENTS.get(accent_key, "#a68b64")
        if theme == "light":
            return {
                "bg": "#fdfaf2" if accent_key == "solar" else ("#f7f4ec" if accent_key == "bronze" else "#f7f6f2"),
                "border": "#e8d6a8" if accent_key == "solar" else ("#d6d0c4" if accent_key == "bronze" else "#dcdad3"),
                "fg": "#1e1e1b",
                "muted": "#6e6b62",
                "hover_bg": "#f7ebd0" if accent_key == "solar" else ("#ebe5d8" if accent_key == "bronze" else "#e8e6df"),
                "sep": "#e3ded2",
                "accent": accent,
            }
        return {
            "bg": "#181510" if accent_key == "solar" else ("#191a18" if accent_key == "bronze" else "#16181c"),
            "border": "#3b301c" if accent_key == "solar" else ("#36332c" if accent_key == "bronze" else "#2a2d34"),
            "fg": "#f4f2eb",
            "muted": "#9c998e",
            "hover_bg": "#2b2214" if accent_key == "solar" else ("#272520" if accent_key == "bronze" else "#23262e"),
            "sep": "#2a2924",
            "accent": accent,
        }

    def _close_popup_menu(self):
        if self.popup_win is not None:
            try:
                self.popup_win.destroy()
            except Exception:
                pass
            self.popup_win = None

    def show_context_menu(self, event):
        self._close_popup_menu()
        pal = self._get_menu_palette()

        pop = tk.Toplevel(self.root)
        self.popup_win = pop
        pop.overrideredirect(True)
        pop.wm_attributes("-topmost", True)
        pop.config(bg=pal["border"])

        outer = tk.Frame(pop, bg=pal["bg"], padx=6, pady=6)
        outer.pack(padx=1, pady=1, fill="both", expand=True)

        # Header
        hdr = tk.Label(
            outer,
            text=f"NOVA · {AVATAR_LABELS.get(self.avatar, 'Companion')}",
            font=("Segoe UI", 8, "bold"),
            fg=pal["accent"],
            bg=pal["bg"],
            anchor="w",
            padx=8,
            pady=3,
        )
        hdr.pack(fill="x")

        def add_sep():
            tk.Frame(outer, height=1, bg=pal["sep"]).pack(fill="x", padx=6, pady=4)

        def add_item(label: str, cmd, active: bool = False, danger: bool = False):
            fg_col = "#ef4444" if danger else (pal["accent"] if active else pal["fg"])
            prefix = "●  " if active else "    "
            lbl = tk.Label(
                outer,
                text=f"{prefix}{label}",
                font=("Segoe UI", 9, "bold" if active else "normal"),
                fg=fg_col,
                bg=pal["bg"],
                anchor="w",
                padx=8,
                pady=5,
                cursor="hand2",
            )
            lbl.pack(fill="x")
            lbl.bind("<Enter>", lambda _e: lbl.config(bg=pal["hover_bg"]))
            lbl.bind("<Leave>", lambda _e: lbl.config(bg=pal["bg"]))
            lbl.bind("<Button-1>", lambda _e: (self._close_popup_menu(), cmd()))

        add_item("Open Mini Access Panel  (Alt+Space)", self.toggle_chat)
        add_item("Voice Dictate  (Alt+Shift+V)", self.toggle_chat)
        add_item("Region Snip  (Alt+Shift+S)", lambda: os.startfile("ms-screenclip:"))
        add_item("Open Full Desktop App", self.open_full_desktop_app)
        add_item("Open in Browser", self.open_full_workspace)
        add_sep()

        tk.Label(outer, text="COMPANION", font=("Segoe UI", 7, "bold"), fg=pal["muted"], bg=pal["bg"], anchor="w", padx=8).pack(fill="x")
        for key, name in AVATAR_LABELS.items():
            add_item(name, lambda k=key: self.set_avatar(k), active=(self.avatar == key))
        add_sep()

        tk.Label(outer, text="SIZE", font=("Segoe UI", 7, "bold"), fg=pal["muted"], bg=pal["bg"], anchor="w", padx=8).pack(fill="x")
        for key, (sz, _) in SIZE_PRESETS.items():
            add_item(f"{key.capitalize()} ({sz}px)", lambda k=key: self.set_size_preset(k), active=(self.size_preset == key))
        add_sep()

        aot = self.config.get("always_on_top", True)
        add_item("Always on Top", self.toggle_always_on_top, active=bool(aot))
        add_item("Reset Position", self.reset_position)
        add_sep()
        add_item("Close Companion", self.exit_companion, danger=True)

        pop.update_idletasks()
        pw = pop.winfo_reqwidth()
        ph = pop.winfo_reqheight()
        sw = self.root.winfo_screenwidth()
        sh = self.root.winfo_screenheight()
        px = min(max(8, event.x_root - pw // 2), sw - pw - 8)
        py = event.y_root - ph - 8 if event.y_root - ph - 8 > 8 else min(event.y_root + 8, sh - ph - 8)
        pop.geometry(f"{pw}x{ph}+{px}+{py}")
        pop.focus_force()
        pop.bind("<FocusOut>", lambda _e: self.root.after(120, self._close_popup_menu))

    # -----------------------------------------------------------------
    # PROACTIVE COMPANION SPEECH BUBBLES
    # -----------------------------------------------------------------
    def _close_speech_bubble(self):
        if self.bubble_win is not None:
            try:
                self.bubble_win.destroy()
            except Exception:
                pass
            self.bubble_win = None

    def show_speech_bubble(self, title: str, body: str):
        self._close_speech_bubble()
        pal = self._get_menu_palette()
        bub = tk.Toplevel(self.root)
        self.bubble_win = bub
        bub.overrideredirect(True)
        bub.wm_attributes("-topmost", True)
        bub.config(bg=pal["accent"])

        inner = tk.Frame(bub, bg=pal["bg"], padx=10, pady=8)
        inner.pack(padx=1, pady=1)

        tk.Label(
            inner, text=title, font=("Segoe UI", 8, "bold"),
            fg=pal["accent"], bg=pal["bg"], anchor="w", justify="left"
        ).pack(fill="x")
        tk.Label(
            inner, text=body, font=("Segoe UI", 9),
            fg=pal["fg"], bg=pal["bg"], anchor="w", justify="left", wraplength=220
        ).pack(fill="x", pady=(2, 0))

        bub.bind("<Button-1>", lambda _e: self._close_speech_bubble())
        for child in inner.winfo_children():
            child.bind("<Button-1>", lambda _e: self._close_speech_bubble())

        bub.update_idletasks()
        bw = bub.winfo_reqwidth()
        bh = bub.winfo_reqheight()
        cx = self.root.winfo_x() + self.canvas_size // 2
        cy = self.root.winfo_y()
        sw = self.root.winfo_screenwidth()
        bx = min(max(10, cx - bw // 2), sw - bw - 10)
        by = max(10, cy - bh - 10)
        bub.geometry(f"{bw}x{bh}+{bx}+{by}")
        self.root.after(6500, self._close_speech_bubble)

    def _poll_proactive_notifications(self):
        def _fetch():
            try:
                req = urllib.request.Request(f"{BACKEND_URL}/api/notifications/pending", headers={"Accept": "application/json"})
                with urllib.request.urlopen(req, timeout=1.2) as resp:
                    if resp.status == 200:
                        data = json.loads(resp.read().decode("utf-8", errors="ignore"))
                        items = data.get("notifications") or []
                        if items:
                            first = items[0]
                            self.root.after(0, lambda: self.show_speech_bubble(
                                str(first.get("title") or "NOVA"),
                                str(first.get("body") or ""),
                            ))
            except Exception:
                pass
        threading.Thread(target=_fetch, daemon=True).start()
        self.root.after(2200, self._poll_proactive_notifications)

    # -----------------------------------------------------------------
    # ACTIONS & LAUNCHER
    # -----------------------------------------------------------------
    def _get_pyw_exe(self) -> str:
        pyw = PROJECT_DIR / ".venv" / "Scripts" / "pythonw.exe"
        py = PROJECT_DIR / ".venv" / "Scripts" / "python.exe"
        return str(pyw if pyw.is_file() else (py if py.is_file() else sys.executable))

    def toggle_chat(self):
        """Summons or toggles the NOVA Floating Mini Access Panel."""
        hwnd = self.find_chat_window(mini_only=True)
        if hwnd:
            if user32.IsIconic(hwnd):
                user32.ShowWindow(hwnd, 9)  # SW_RESTORE
                user32.SetForegroundWindow(hwnd)
            elif user32.GetForegroundWindow() == hwnd:
                user32.ShowWindow(hwnd, 6)  # SW_MINIMIZE (toggle off)
            else:
                user32.SetForegroundWindow(hwnd)
            return

        self.launch_chat_window()

    def launch_chat_window(self):
        """Launches the adjustable frameless Mini Access Panel (left-click / Alt+Space)."""
        window_script = PROJECT_DIR / "nova_desktop_window.py"
        if window_script.is_file():
            try:
                self.chat_process = subprocess.Popen(
                    [self._get_pyw_exe(), str(window_script), "--mode", "mini"],
                    cwd=str(PROJECT_ROOT if "PROJECT_ROOT" in globals() else PROJECT_DIR),
                    creationflags=subprocess.CREATE_NEW_PROCESS_GROUP | subprocess.CREATE_NO_WINDOW,
                )
                self.root.after(900, self.focus_chat_window)
                return
            except Exception as e:
                print(f"[NOVA Companion] Error launching mini panel: {e}")

        browser_exe = find_browser_engine()
        if browser_exe:
            browser_cmd = [
                str(browser_exe),
                f"--app={FRONTEND_DESKTOP_URL}/?view=compact&desktop=1",
                "--window-size=440,640",
                f"--user-data-dir={PROJECT_DIR / 'runtime' / 'desktop_profile'}",
                "--class=NOVA",
                "--name=NOVA",
                "--disable-extensions",
                "--no-first-run",
                "--no-default-browser-check",
                "--disable-features=Translate",
                "--disable-pinch"
            ]
            try:
                self.chat_process = subprocess.Popen(
                    browser_cmd,
                    creationflags=subprocess.CREATE_NEW_PROCESS_GROUP
                )
                self.root.after(800, self.focus_chat_window)
                return
            except Exception as e:
                print(f"[NOVA Companion] Error launching app window: {e}")

        webbrowser.open(f"{FRONTEND_DESKTOP_URL}/?view=compact")

    def open_full_desktop_app(self):
        """Launches or focuses the full frameless NOVA Desktop Application."""
        hwnd = self.find_chat_window(mini_only=False)
        if hwnd:
            user32.ShowWindow(hwnd, 9)
            user32.SetForegroundWindow(hwnd)
            return
        window_script = PROJECT_DIR / "nova_desktop_window.py"
        if window_script.is_file():
            subprocess.Popen(
                [self._get_pyw_exe(), str(window_script), "--mode", "full"],
                cwd=str(PROJECT_DIR),
                creationflags=subprocess.CREATE_NEW_PROCESS_GROUP | subprocess.CREATE_NO_WINDOW,
            )

    def focus_chat_window(self):
        hwnd = self.find_chat_window(mini_only=True) or self.find_chat_window(mini_only=False)
        if hwnd:
            user32.ShowWindow(hwnd, 9)
            user32.SetForegroundWindow(hwnd)

    def find_chat_window(self, mini_only: bool = True) -> int | None:
        """Finds the HWND of the open NOVA Mini Access Panel or Full Desktop App window."""
        result_hwnd = []

        def enum_windows_callback(hwnd, _):
            if user32.IsWindowVisible(hwnd):
                length = user32.GetWindowTextLengthW(hwnd)
                if length > 0:
                    buff = ctypes.create_unicode_buffer(length + 1)
                    user32.GetWindowTextW(hwnd, buff, length + 1)
                    title = buff.value
                    if title == "NOVA Companion" or hwnd == self.root.winfo_id():
                        return True
                    if mini_only and title == "NOVA Mini Access":
                        result_hwnd.append(hwnd)
                    elif not mini_only and ("NOVA" in title and title != "NOVA Mini Access"):
                        result_hwnd.append(hwnd)
            return True

        WNDENUMPROC = ctypes.WINFUNCTYPE(ctypes.c_bool, wintypes.HWND, wintypes.LPARAM)
        user32.EnumWindows(WNDENUMPROC(enum_windows_callback), 0)
        return result_hwnd[0] if result_hwnd else None

    def open_full_workspace(self):
        """Opens the complete full-page NOVA web workspace in the default browser."""
        webbrowser.open(FRONTEND_WORKSPACE_URL)

    def toggle_always_on_top(self):
        curr = self.config.get("always_on_top", True)
        self.config["always_on_top"] = not curr
        self.root.wm_attributes("-topmost", self.config["always_on_top"])
        save_config(self.config)

    def reset_position(self):
        screen_w = self.root.winfo_screenwidth()
        screen_h = self.root.winfo_screenheight()
        self.x = screen_w - self.pill_width - 24
        self.y = screen_h - self.canvas_size - 68
        self.root.geometry(f"+{self.x}+{self.y}")
        self.config["x"] = self.x
        self.config["y"] = self.y
        save_config(self.config)

    def exit_companion(self):
        self.hotkey_running = False
        self.root.destroy()
        sys.exit(0)

    # -----------------------------------------------------------------
    # GLOBAL KEYBOARD SHORTCUT LISTENER (ALT + SPACE)
    # -----------------------------------------------------------------
    def start_hotkey_listener(self):
        def hotkey_loop():
            HOTKEY_ID = 8888
            HOTKEY_DICTATE_ID = 8889
            HOTKEY_SNIP_ID = 8890
            # Register ALT + SPACE (Mini Panel), ALT + SHIFT + V (Dictate), ALT + SHIFT + S (Screen Snip)
            res = user32.RegisterHotKey(None, HOTKEY_ID, MOD_ALT, VK_SPACE)
            if not res:
                print("[NOVA Companion] Warning: Could not register global shortcut Alt+Space (may already be in use).")
            user32.RegisterHotKey(None, HOTKEY_DICTATE_ID, MOD_ALT | MOD_SHIFT, 0x56)
            user32.RegisterHotKey(None, HOTKEY_SNIP_ID, MOD_ALT | MOD_SHIFT, 0x53)

            msg = wintypes.MSG()
            while self.hotkey_running:
                has_msg = user32.PeekMessageW(ctypes.byref(msg), None, 0, 0, 1)  # PM_REMOVE
                if has_msg:
                    if msg.message == WM_HOTKEY:
                        if msg.wParam == HOTKEY_ID:
                            self.root.after(0, self.toggle_chat)
                        elif msg.wParam == HOTKEY_DICTATE_ID:
                            self.root.after(0, self.toggle_chat)
                        elif msg.wParam == HOTKEY_SNIP_ID:
                            self.root.after(0, lambda: os.startfile("ms-screenclip:"))
                    user32.TranslateMessage(ctypes.byref(msg))
                    user32.DispatchMessageW(ctypes.byref(msg))
                else:
                    time.sleep(0.04)

            user32.UnregisterHotKey(None, HOTKEY_ID)
            user32.UnregisterHotKey(None, HOTKEY_DICTATE_ID)
            user32.UnregisterHotKey(None, HOTKEY_SNIP_ID)

        self.hotkey_thread = threading.Thread(target=hotkey_loop, daemon=True)
        self.hotkey_thread.start()

    # -----------------------------------------------------------------
    # AGENT STATUS SYNCHRONIZATION
    # -----------------------------------------------------------------
    def start_agent_status_polling(self):
        def poll_loop():
            while True:
                try:
                    req = urllib.request.Request(f"{BACKEND_URL}/api/status", headers={"Accept": "application/json"})
                    with urllib.request.urlopen(req, timeout=1.5) as response:
                        if response.status == 200:
                            data = json.loads(response.read().decode("utf-8", errors="ignore"))
                            status = data.get("status", "idle")
                            if status in ("running", "thinking", "executing"):
                                self.state = "working" if status == "executing" else "thinking"
                            elif self.state in ("working", "thinking"):
                                self.state = "success"
                                time.sleep(1.2)
                                self.state = "idle"
                            else:
                                self.state = "idle"
                except Exception:
                    # Backend may be starting or idle
                    if self.state in ("working", "thinking"):
                        self.state = "idle"
                time.sleep(0.8)

        threading.Thread(target=poll_loop, daemon=True).start()


# =====================================================================
# MAIN ENTRY POINT
# =====================================================================

def main():
    # Ensure single instance of NOVA Companion via Win32 Mutex
    mutex = kernel32.CreateMutexW(None, False, "Global\\NOVA_Desktop_Companion_Mutex")
    if kernel32.GetLastError() == 183:  # ERROR_ALREADY_EXISTS
        print("[NOVA Companion] Another instance is already running. Exiting duplicate.")
        return

    root = tk.Tk()
    root.title("NOVA Companion")
    app = NovaCompanion(root)
    root.mainloop()


if __name__ == "__main__":
    main()
