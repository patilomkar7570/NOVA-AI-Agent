"""Browser-agnostic discovery, selection, configuration, and Playwright abstraction layer.

Supports multiple browser families without hardcoding a single browser:
- Chromium family: Brave, Google Chrome, Microsoft Edge, Opera, Opera GX, Vivaldi, Chromium, etc.
- Firefox family: Mozilla Firefox, Firefox Developer Edition, Firefox Nightly, etc.
"""
from __future__ import annotations

from dataclasses import asdict, dataclass, field
import json
import os
from pathlib import Path
import re
import shutil
import subprocess
import threading
import time
from typing import Any, Mapping

# Backward-compatible tuple of core browser IDs plus full extensible registry
SUPPORTED_BROWSERS = (
    "brave",
    "edge",
    "chrome",
    "opera",
    "opera_gx",
    "vivaldi",
    "chromium",
    "firefox",
    "firefox_dev",
)

BROWSER_FAMILIES = ("chromium", "firefox")


@dataclass(frozen=True)
class BrowserDescriptor:
    id: str
    display_name: str
    family: str  # "chromium" | "firefox"
    process_names: tuple[str, ...]
    prog_id_keywords: tuple[str, ...]
    windows_rel_paths: tuple[tuple[str, ...], ...]
    app_path_exes: tuple[str, ...] = ()
    posix_bins: tuple[str, ...] = ()
    launch_channel: str | None = None
    supports_cdp: bool = True
    supports_persistent_context: bool = True


_BROWSER_REGISTRY: tuple[BrowserDescriptor, ...] = (
    BrowserDescriptor(
        id="edge",
        display_name="Microsoft Edge",
        family="chromium",
        process_names=("msedge.exe", "microsoft-edge"),
        prog_id_keywords=("msedge", "microsoftedge", "edge"),
        windows_rel_paths=(("Microsoft", "Edge", "Application", "msedge.exe"),),
        app_path_exes=("msedge.exe",),
        posix_bins=("microsoft-edge", "microsoft-edge-stable"),
        launch_channel="msedge",
        supports_cdp=True,
    ),
    BrowserDescriptor(
        id="chrome",
        display_name="Google Chrome",
        family="chromium",
        process_names=("chrome.exe", "google-chrome"),
        prog_id_keywords=("chrome", "googlechrome"),
        windows_rel_paths=(("Google", "Chrome", "Application", "chrome.exe"),),
        app_path_exes=("chrome.exe",),
        posix_bins=("google-chrome", "google-chrome-stable"),
        launch_channel="chrome",
        supports_cdp=True,
    ),
    BrowserDescriptor(
        id="brave",
        display_name="Brave",
        family="chromium",
        process_names=("brave.exe", "brave-browser"),
        prog_id_keywords=("brave",),
        windows_rel_paths=(("BraveSoftware", "Brave-Browser", "Application", "brave.exe"),),
        app_path_exes=("brave.exe",),
        posix_bins=("brave-browser", "brave"),
        supports_cdp=True,
    ),
    BrowserDescriptor(
        id="opera",
        display_name="Opera",
        family="chromium",
        process_names=("opera.exe", "opera"),
        prog_id_keywords=("opera", "operastable"),
        windows_rel_paths=(
            ("Opera", "opera.exe"),
            ("Programs", "Opera", "opera.exe"),
        ),
        app_path_exes=("opera.exe",),
        posix_bins=("opera",),
        supports_cdp=True,
    ),
    BrowserDescriptor(
        id="opera_gx",
        display_name="Opera GX",
        family="chromium",
        process_names=("opera.exe", "operagx.exe"),
        prog_id_keywords=("operagx", "opera gx"),
        windows_rel_paths=(
            ("Opera GX", "opera.exe"),
            ("Programs", "Opera GX", "opera.exe"),
        ),
        app_path_exes=("operagx.exe",),
        supports_cdp=True,
    ),
    BrowserDescriptor(
        id="vivaldi",
        display_name="Vivaldi",
        family="chromium",
        process_names=("vivaldi.exe", "vivaldi"),
        prog_id_keywords=("vivaldi",),
        windows_rel_paths=(("Vivaldi", "Application", "vivaldi.exe"),),
        app_path_exes=("vivaldi.exe",),
        posix_bins=("vivaldi", "vivaldi-stable"),
        supports_cdp=True,
    ),
    BrowserDescriptor(
        id="chromium",
        display_name="Chromium",
        family="chromium",
        process_names=("chrome.exe", "chromium.exe", "chromium"),
        prog_id_keywords=("chromium",),
        windows_rel_paths=(("Chromium", "Application", "chrome.exe"),),
        app_path_exes=("chromium.exe",),
        posix_bins=("chromium", "chromium-browser"),
        supports_cdp=True,
    ),
    BrowserDescriptor(
        id="firefox",
        display_name="Mozilla Firefox",
        family="firefox",
        process_names=("firefox.exe", "firefox"),
        prog_id_keywords=("firefox", "firefoxurl"),
        windows_rel_paths=(("Mozilla Firefox", "firefox.exe"),),
        app_path_exes=("firefox.exe",),
        posix_bins=("firefox",),
        supports_cdp=False,
    ),
    BrowserDescriptor(
        id="firefox_dev",
        display_name="Firefox Developer Edition",
        family="firefox",
        process_names=("firefox.exe", "firefox-developer-edition"),
        prog_id_keywords=("firefoxdev", "firefoxdeveloperedition"),
        windows_rel_paths=(("Firefox Developer Edition", "firefox.exe"),),
        posix_bins=("firefox-developer-edition",),
        supports_cdp=False,
    ),
)

_DESCRIPTOR_BY_ID: dict[str, BrowserDescriptor] = {d.id: d for d in _BROWSER_REGISTRY}
PROCESS_NAMES: dict[str, str] = {d.id: d.process_names[0] for d in _BROWSER_REGISTRY}


@dataclass(frozen=True)
class BrowserConfig:
    name: str
    executable_path: str
    profile_path: str
    detected_from: str
    launch_channel: str | None = None
    family: str = "chromium"
    supports_cdp: bool = True

    @property
    def display_name(self) -> str:
        desc = _DESCRIPTOR_BY_ID.get(self.name)
        return desc.display_name if desc else self.name.replace("_", " ").title()


@dataclass
class DetectedBrowser:
    id: str
    display_name: str
    family: str
    executable_path: str
    detected_from: str
    launch_channel: str | None = None
    supports_cdp: bool = True
    available_profiles: list[str] = field(default_factory=list)
    valid: bool = True

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


_DISCOVERY_LOCK = threading.Lock()
_DISCOVERY_CACHE: dict[str, Any] = {"timestamp": 0.0, "browsers": []}
_DISCOVERY_TTL_SECONDS = 30.0
_LAST_BROWSER_ERROR: str = ""


def invalidate_browser_cache() -> None:
    with _DISCOVERY_LOCK:
        _DISCOVERY_CACHE["timestamp"] = 0.0
        _DISCOVERY_CACHE["browsers"] = []


def get_last_browser_error() -> str:
    return _LAST_BROWSER_ERROR


def set_last_browser_error(msg: str) -> None:
    global _LAST_BROWSER_ERROR
    _LAST_BROWSER_ERROR = str(msg or "").strip()


def _settings_file_path(base_dir: str | os.PathLike[str] | None = None) -> Path:
    root = Path(base_dir or Path(__file__).resolve().parent)
    rt = root / "runtime"
    rt.mkdir(parents=True, exist_ok=True)
    return rt / "nova_browser_settings.json"


def get_browser_settings(base_dir: str | os.PathLike[str] | None = None) -> dict[str, Any]:
    defaults: dict[str, Any] = {
        "preferred_browser": "auto",
        "auto_select": True,
        "allow_fallback": True,
        "use_existing_profile": False,
        "existing_profile_name": "",
    }
    cfg_path = _settings_file_path(base_dir)
    if cfg_path.is_file():
        try:
            loaded = json.loads(cfg_path.read_text(encoding="utf-8"))
            if isinstance(loaded, dict):
                defaults.update(loaded)
        except Exception:
            pass
    return defaults


def save_browser_settings(patch: Mapping[str, Any], base_dir: str | os.PathLike[str] | None = None) -> dict[str, Any]:
    cfg = get_browser_settings(base_dir)
    for key in ("preferred_browser", "auto_select", "allow_fallback", "use_existing_profile", "existing_profile_name"):
        if key in patch:
            cfg[key] = patch[key]
    pref = str(cfg.get("preferred_browser") or "auto").strip().casefold()
    cfg["preferred_browser"] = pref or "auto"
    cfg["auto_select"] = bool(cfg.get("auto_select", True))
    cfg["allow_fallback"] = bool(cfg.get("allow_fallback", True))
    cfg["use_existing_profile"] = bool(cfg.get("use_existing_profile", False))
    cfg["existing_profile_name"] = str(cfg.get("existing_profile_name") or "").strip()
    cfg_path = _settings_file_path(base_dir)
    cfg_path.write_text(json.dumps(cfg, indent=2), encoding="utf-8")
    invalidate_browser_cache()
    return cfg


def browser_from_prog_id(prog_id: str | None) -> str | None:
    """Map Windows URL-handler ProgIDs or executable names to a registered browser ID."""
    value = (prog_id or "").strip().casefold()
    if not value:
        return None
    if "operagx" in value or "opera gx" in value:
        return "opera_gx"
    if "firefoxdev" in value or "firefoxdeveloperedition" in value:
        return "firefox_dev"
    for desc in _BROWSER_REGISTRY:
        if any(kw in value for kw in desc.prog_id_keywords):
            return desc.id
    return None


def choose_browser_name(default_prog_id: str | None, override: str | None = "auto") -> str:
    """Choose a supported browser; unsupported Windows defaults fall back to Edge."""
    requested = (override or "auto").strip().casefold()
    if requested not in ("", "auto"):
        aliases = {
            "brave-browser": "brave",
            "microsoft-edge": "edge",
            "google-chrome": "chrome",
            "operagx": "opera_gx",
            "opera-gx": "opera_gx",
            "mozilla-firefox": "firefox",
            "firefox-dev": "firefox_dev",
        }
        requested = aliases.get(requested, requested)
        if requested not in _DESCRIPTOR_BY_ID:
            raise ValueError(
                f"Unsupported NOVA_BROWSER={override!r}. Choose auto or one of: {', '.join(SUPPORTED_BROWSERS)}."
            )
        return requested
    return browser_from_prog_id(default_prog_id) or "edge"


def _windows_default_prog_id() -> str | None:
    if os.name != "nt":
        return None
    try:
        import winreg
        key_path = r"Software\Microsoft\Windows\Shell\Associations\UrlAssociations\https\UserChoice"
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER, key_path) as key:
            value, _ = winreg.QueryValueEx(key, "ProgId")
            return str(value)
    except (OSError, ImportError):
        return None


def _default_handler_executable(prog_id: str | None) -> str | None:
    if os.name != "nt" or not prog_id:
        return None
    try:
        import winreg
        key_path = rf"{prog_id}\shell\open\command"
        with winreg.OpenKey(winreg.HKEY_CLASSES_ROOT, key_path) as key:
            command, _ = winreg.QueryValueEx(key, None)
        command = str(command).strip()
        quoted = re.match(r'^\s*"([^\"]+\.exe)"', command, flags=re.IGNORECASE)
        candidate = quoted.group(1) if quoted else (command.split()[0].strip('"') if command else "")
        return candidate if candidate and Path(candidate).is_file() else None
    except (OSError, ImportError, IndexError):
        return None


def _windows_app_path_executable(exe_name: str) -> str | None:
    if os.name != "nt" or not exe_name:
        return None
    try:
        import winreg
        for root_hive in (winreg.HKEY_CURRENT_USER, winreg.HKEY_LOCAL_MACHINE):
            try:
                with winreg.OpenKey(root_hive, rf"SOFTWARE\Microsoft\Windows\CurrentVersion\App Paths\{exe_name}") as key:
                    val, _ = winreg.QueryValueEx(key, None)
                    candidate = str(val or "").strip().strip('"')
                    if candidate and Path(candidate).is_file():
                        return candidate
            except OSError:
                continue
    except ImportError:
        pass
    return None


def _candidate_paths(browser: str, env: Mapping[str, str]) -> list[str]:
    desc = _DESCRIPTOR_BY_ID.get(browser)
    if desc is None:
        return []
    paths: list[str] = []
    if os.name == "nt":
        local = env.get("LOCALAPPDATA", "")
        pf = env.get("PROGRAMFILES", r"C:\Program Files")
        pf86 = env.get("PROGRAMFILES(X86)", r"C:\Program Files (x86)")
        bases = [Path(local), Path(pf), Path(pf86)] if browser != "edge" else [Path(pf86), Path(pf), Path(local)]
        for rel in desc.windows_rel_paths:
            for base in bases:
                if str(base):
                    paths.append(str(base.joinpath(*rel)))
        for exe_name in desc.app_path_exes:
            reg_path = _windows_app_path_executable(exe_name)
            if reg_path:
                paths.append(reg_path)
    for bin_name in desc.posix_bins + desc.process_names:
        found = shutil.which(bin_name)
        if found:
            paths.append(found)
    return list(dict.fromkeys(paths))


def _find_executable(browser: str, env: Mapping[str, str], preferred: str | None = None) -> str | None:
    candidates = ([preferred] if preferred else []) + _candidate_paths(browser, env)
    for candidate in candidates:
        if candidate and Path(candidate).is_file():
            return str(Path(candidate).resolve())
    return None


def _detect_profiles_for_browser(browser_id: str, env: Mapping[str, str]) -> list[str]:
    """Detect profile directory names without reading private cookies or credentials."""
    profiles: list[str] = []
    if os.name != "nt":
        return profiles
    local = Path(env.get("LOCALAPPDATA", ""))
    roaming = Path(env.get("APPDATA", ""))
    user_data_dirs: dict[str, Path] = {
        "chrome": local / "Google" / "Chrome" / "User Data",
        "edge": local / "Microsoft" / "Edge" / "User Data",
        "brave": local / "BraveSoftware" / "Brave-Browser" / "User Data",
        "vivaldi": local / "Vivaldi" / "User Data",
        "chromium": local / "Chromium" / "User Data",
        "opera": roaming / "Opera Software" / "Opera Stable",
        "opera_gx": roaming / "Opera Software" / "Opera GX Stable",
    }
    if browser_id in ("firefox", "firefox_dev"):
        ff_dir = roaming / "Mozilla" / "Firefox" / "Profiles"
        if ff_dir.is_dir():
            profiles = [p.name for p in sorted(ff_dir.iterdir()) if p.is_dir()][:8]
        return profiles
    ud = user_data_dirs.get(browser_id)
    if ud and ud.is_dir():
        for p in sorted(ud.iterdir()):
            if p.is_dir() and (p.name == "Default" or p.name.startswith("Profile ")):
                profiles.append(p.name)
    return profiles[:8]


def discover_browsers(
    environ: Mapping[str, str] | None = None,
    use_cache: bool = True,
) -> list[DetectedBrowser]:
    """Discover all compatible installed browsers on the system."""
    env = os.environ if environ is None else environ
    if use_cache and environ is None:
        with _DISCOVERY_LOCK:
            if time.time() - float(_DISCOVERY_CACHE["timestamp"]) < _DISCOVERY_TTL_SECONDS and _DISCOVERY_CACHE["browsers"]:
                return list(_DISCOVERY_CACHE["browsers"])

    prog_id = _windows_default_prog_id()
    default_kind = browser_from_prog_id(prog_id)
    found: list[DetectedBrowser] = []

    for desc in _BROWSER_REGISTRY:
        preferred = _default_handler_executable(prog_id) if desc.id == default_kind else None
        exe = _find_executable(desc.id, env, preferred=preferred)
        if not exe:
            continue
        source = (
            f"Windows default browser ({prog_id})"
            if desc.id == default_kind and default_kind
            else "System installation"
        )
        standard_paths = {str(Path(p).resolve()).casefold() for p in _candidate_paths(desc.id, env)}
        is_std = not preferred or str(Path(preferred).resolve()).casefold() in standard_paths
        channel = desc.launch_channel if is_std else None
        found.append(
            DetectedBrowser(
                id=desc.id,
                display_name=desc.display_name,
                family=desc.family,
                executable_path=exe,
                detected_from=source,
                launch_channel=channel,
                supports_cdp=desc.supports_cdp,
                available_profiles=_detect_profiles_for_browser(desc.id, env),
                valid=True,
            )
        )

    if use_cache and environ is None:
        with _DISCOVERY_LOCK:
            _DISCOVERY_CACHE["timestamp"] = time.time()
            _DISCOVERY_CACHE["browsers"] = list(found)

    return found


def _profile_dir_for_browser(browser_id: str, root: Path) -> Path:
    if browser_id == "brave":
        return root / "BraveAgentProfile"
    return root / "NOVA_BrowserProfiles" / browser_id


def select_browser_candidates(
    base_dir: str | os.PathLike[str] | None = None,
    environ: Mapping[str, str] | None = None,
    excluded: set[str] | None = None,
) -> list[BrowserConfig]:
    """Return ordered BrowserConfig candidates honoring user preferences, system default, and fallback."""
    env = os.environ if environ is None else environ
    root = Path(base_dir or Path(__file__).resolve().parent)
    settings = get_browser_settings(root)
    skip = excluded or set()

    # Check explicit custom path first (NOVA_BROWSER_PATH or legacy NOVA_BRAVE_EXECUTABLE)
    custom_path = env.get("NOVA_BROWSER_PATH", "").strip() or env.get("NOVA_BRAVE_EXECUTABLE", "").strip()
    override = env.get("NOVA_BROWSER", "").strip() or str(settings.get("preferred_browser") or "auto").strip()

    if custom_path:
        custom = Path(custom_path).expanduser()
        if not custom.is_file():
            raise FileNotFoundError(f"Configured browser executable does not exist: {custom_path}")
        inferred = browser_from_prog_id(custom.name) or "chromium"
        desc = _DESCRIPTOR_BY_ID.get(inferred)
        return [
            BrowserConfig(
                name=inferred,
                executable_path=str(custom.resolve()),
                profile_path=str(_profile_dir_for_browser(inferred, root).resolve()),
                detected_from="NOVA_BROWSER_PATH",
                launch_channel=None,
                family=desc.family if desc else "chromium",
                supports_cdp=desc.supports_cdp if desc else True,
            )
        ]

    discovered = discover_browsers(environ=env, use_cache=(environ is None))
    by_id = {b.id: b for b in discovered}
    prog_id = _windows_default_prog_id()
    default_id = browser_from_prog_id(prog_id)

    ordered_ids: list[str] = []
    if override not in ("", "auto"):
        selected = choose_browser_name(prog_id, override)
        ordered_ids.append(selected)
        if settings.get("allow_fallback", True):
            if default_id and default_id not in ordered_ids:
                ordered_ids.append(default_id)
            for b in discovered:
                if b.id not in ordered_ids:
                    ordered_ids.append(b.id)
    else:
        if default_id and default_id in by_id:
            ordered_ids.append(default_id)
        for b in discovered:
            if b.id not in ordered_ids:
                ordered_ids.append(b.id)

    configs: list[BrowserConfig] = []
    for bid in ordered_ids:
        if bid in skip:
            continue
        item = by_id.get(bid)
        if not item:
            continue
        configs.append(
            BrowserConfig(
                name=item.id,
                executable_path=item.executable_path,
                profile_path=str(_profile_dir_for_browser(item.id, root).resolve()),
                detected_from=item.detected_from,
                launch_channel=item.launch_channel,
                family=item.family,
                supports_cdp=item.supports_cdp,
            )
        )
    return configs


def detect_browser(
    base_dir: str | os.PathLike[str] | None = None,
    environ: Mapping[str, str] | None = None,
) -> BrowserConfig:
    """Resolve the top compatible browser configuration or raise a clear FileNotFoundError."""
    candidates = select_browser_candidates(base_dir=base_dir, environ=environ)
    if not candidates:
        raise FileNotFoundError(
            "No compatible browser was found on this system. Install Microsoft Edge, Google Chrome, "
            "Brave, Opera, Vivaldi, or Mozilla Firefox, or set NOVA_BROWSER_PATH."
        )
    return candidates[0]


def terminate_browser_for_profile(
    browser_name: str,
    profile_path: str,
    timeout: float = 6.0,
) -> bool:
    """Stop only the browser process whose command line contains NOVA's dedicated profile."""
    if os.name != "nt":
        return False
    if os.environ.get("NOVA_TEST_MODE") == "1" or os.environ.get("NOVA_SANDBOX_MODE") == "1":
        return True
    desc = _DESCRIPTOR_BY_ID.get(browser_name)
    proc_name = desc.process_names[0] if desc else PROCESS_NAMES.get(browser_name)
    if not proc_name:
        return False
    profile = str(Path(profile_path).resolve())
    escaped = profile.replace("'", "''")
    script = (
        f"$profile = [System.IO.Path]::GetFullPath('{escaped}'); "
        f"Get-CimInstance Win32_Process -Filter \"Name='{proc_name}'\" | "
        "Where-Object { $_.CommandLine -and "
        "$_.CommandLine.IndexOf($profile, [StringComparison]::OrdinalIgnoreCase) -ge 0 } | "
        "ForEach-Object { Stop-Process -Id $_.ProcessId -Force -ErrorAction SilentlyContinue }"
    )
    try:
        subprocess.run(
            ["powershell.exe", "-NoProfile", "-NonInteractive", "-Command", script],
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
            timeout=timeout,
            check=False,
        )
        time.sleep(0.25)
        return True
    except Exception:
        return False


class BrowserSession:
    """Unified browser-agnostic Playwright automation abstraction."""

    def __init__(self, playwright_instance: Any, context: Any, page: Any, config: BrowserConfig):
        self.playwright = playwright_instance
        self.context = context
        self.page = page
        self.config = config

    @property
    def family(self) -> str:
        return self.config.family

    def is_alive(self) -> bool:
        try:
            if self.page is None or self.context is None:
                return False
            if self.page.is_closed():
                return False
            _ = self.page.url
            return True
        except Exception:
            return False

    def open_url(self, url: str, timeout: int = 30000) -> str:
        self.page.goto(url, wait_until="domcontentloaded", timeout=timeout)
        return self.page.url

    def go_back(self) -> None:
        self.page.go_back(wait_until="domcontentloaded")

    def go_forward(self) -> None:
        self.page.go_forward(wait_until="domcontentloaded")

    def reload(self) -> None:
        self.page.reload(wait_until="domcontentloaded")

    def inspect_page(self) -> dict[str, Any]:
        return {
            "url": self.page.url,
            "title": self.page.title(),
            "browser": self.config.display_name,
            "family": self.config.family,
        }

    def read_page_content(self, limit: int = 4000) -> str:
        text = self.page.evaluate("() => (document.body && document.body.innerText) || ''")
        return str(text or "")[:limit]

    def find_elements(self, selector: str) -> list[Any]:
        return self.page.locator(selector).all()

    def click(self, selector: str, timeout: int = 10000) -> None:
        self.page.locator(selector).first.click(timeout=timeout)

    def type_text(self, selector: str, text: str, timeout: int = 10000) -> None:
        self.page.locator(selector).first.fill(text, timeout=timeout)

    def fill_form(self, fields: Mapping[str, str]) -> None:
        for selector, value in fields.items():
            self.type_text(selector, value)

    def list_tabs(self) -> list[Any]:
        return list(self.context.pages)

    def new_tab(self, url: str | None = None) -> Any:
        tab = self.context.new_page()
        if url:
            tab.goto(url, wait_until="domcontentloaded")
        self.page = tab
        return tab

    def switch_tab(self, index: int) -> Any:
        pages = self.list_tabs()
        self.page = pages[index]
        self.page.bring_to_front()
        return self.page

    def screenshot(self, path: str | os.PathLike[str] | None = None) -> bytes:
        return self.page.screenshot(path=str(path) if path else None)

    def wait_for_navigation(self, timeout: int = 15000) -> None:
        self.page.wait_for_load_state("domcontentloaded", timeout=timeout)

    def close(self) -> None:
        try:
            if self.context is not None:
                self.context.close()
        except Exception:
            pass
        try:
            if self.playwright is not None:
                self.playwright.stop()
        except Exception:
            pass
        self.context = None
        self.page = None
        self.playwright = None


def launch_browser_session(
    sync_playwright_fn: Any,
    *,
    base_dir: str | os.PathLike[str] | None = None,
    headless: bool = False,
    click_timeout: int = 10000,
    cdp_port: int = 9222,
    excluded_browsers: set[str] | None = None,
) -> BrowserSession:
    """Launch a compatible browser with automatic multi-browser fallback and capability handling."""
    candidates = select_browser_candidates(base_dir=base_dir, excluded=excluded_browsers)
    if not candidates:
        err = (
            "No compatible browser found. Install Edge, Chrome, Brave, Opera, Vivaldi, or Firefox, "
            "or set NOVA_BROWSER_PATH."
        )
        set_last_browser_error(err)
        raise FileNotFoundError(err)

    failed = set(excluded_browsers or set())
    last_exc: Exception | None = None

    for cfg in candidates:
        if cfg.name in failed:
            continue
        pw = None
        ctx = None
        try:
            os.makedirs(cfg.profile_path, exist_ok=True)
            terminate_browser_for_profile(cfg.name, cfg.profile_path)
            pw = sync_playwright_fn().start()

            if cfg.family == "firefox":
                ctx = pw.firefox.launch_persistent_context(
                    user_data_dir=cfg.profile_path,
                    headless=headless,
                    executable_path=cfg.executable_path,
                    viewport={"width": 1400, "height": 900},
                )
            else:
                # Try optional CDP attach first for live Chromium tab bridge
                if cfg.supports_cdp:
                    try:
                        import urllib.request
                        with urllib.request.urlopen(f"http://127.0.0.1:{cdp_port}/json/version", timeout=0.2) as r:
                            if r.status == 200:
                                data = json.loads(r.read().decode())
                                ws_url = data.get("webSocketDebuggerUrl")
                                if ws_url:
                                    br = pw.chromium.connect_over_cdp(ws_url)
                                    if br.contexts:
                                        ctx = br.contexts[0]
                    except Exception:
                        ctx = None

                if ctx is None:
                    launch_kwargs: dict[str, Any] = {
                        "user_data_dir": cfg.profile_path,
                        "headless": headless,
                        "viewport": {"width": 1400, "height": 900},
                        "args": [
                            "--disable-blink-features=AutomationControlled",
                            "--disable-background-networking",
                            "--disable-component-update",
                            "--disable-default-apps",
                            "--no-first-run",
                            "--no-default-browser-check",
                        ],
                    }
                    if cfg.launch_channel:
                        launch_kwargs["channel"] = cfg.launch_channel
                    else:
                        launch_kwargs["executable_path"] = cfg.executable_path
                    ctx = pw.chromium.launch_persistent_context(**launch_kwargs)

            try:
                ctx.add_init_script("Object.defineProperty(navigator, 'webdriver', { get: () => undefined });")
            except Exception:
                pass

            page = ctx.pages[0] if ctx.pages else ctx.new_page()
            page.set_default_timeout(click_timeout)
            set_last_browser_error("")
            return BrowserSession(pw, ctx, page, cfg)
        except Exception as exc:
            last_exc = exc
            failed.add(cfg.name)
            set_last_browser_error(f"{cfg.display_name} failed to launch: {exc}")
            try:
                if ctx is not None:
                    ctx.close()
            except Exception:
                pass
            try:
                if pw is not None:
                    pw.stop()
            except Exception:
                pass

    raise RuntimeError(f"All compatible browsers failed to launch. Last error: {last_exc}")
