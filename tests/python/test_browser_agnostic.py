import os
import tempfile
import unittest
from pathlib import Path
from unittest import mock

import nova_browser_runtime as nbr


class _FakeLocator:
    def __init__(self, count=1, text="Click Me"):
        self._count = count
        self._text = text
        self.clicked = False
        self.filled_with = None
        self.typed_with = None

    @property
    def first(self):
        return self

    def count(self):
        return self._count

    def click(self, timeout=None):
        self.clicked = True

    def fill(self, value, timeout=None):
        self.filled_with = value

    def type(self, value, delay=0, timeout=None):
        self.typed_with = value

    def inner_text(self):
        return self._text


class _FakePage:
    def __init__(self, url="https://example.com", title="Example"):
        self.url = url
        self._title = title
        self._closed = False
        self.locators = {}

    def is_closed(self):
        return self._closed

    def title(self):
        return self._title

    def goto(self, url, wait_until="domcontentloaded", timeout=30000):
        self.url = url

    def go_back(self, wait_until="domcontentloaded", timeout=15000):
        self.url = "https://previous.example"

    def go_forward(self, wait_until="domcontentloaded", timeout=15000):
        self.url = "https://next.example"

    def reload(self, wait_until="domcontentloaded", timeout=20000):
        pass

    def evaluate(self, script):
        if "document.body.innerText" in script:
            return "Hello World Body"
        return []

    def content(self):
        return "<html><body>Hello World Body</body></html>"

    def locator(self, selector):
        if selector not in self.locators:
            self.locators[selector] = _FakeLocator()
        return self.locators[selector]

    def screenshot(self, path=None, full_page=False):
        if path:
            Path(path).write_bytes(b"fake-png")
        return b"fake-png"

    def wait_for_load_state(self, state="domcontentloaded", timeout=15000):
        pass

    def bring_to_front(self):
        pass

    def close(self):
        self._closed = True


class _FakeContext:
    def __init__(self):
        self.pages = [_FakePage()]
        self.closed = False

    def new_page(self):
        p = _FakePage(url="about:blank", title="New Tab")
        self.pages.append(p)
        return p

    def close(self):
        self.closed = True


class _FakeBrowser:
    def __init__(self, context=None):
        self.contexts = [context or _FakeContext()]
        self.closed = False

    def new_context(self):
        ctx = _FakeContext()
        self.contexts.append(ctx)
        return ctx

    def close(self):
        self.closed = True


class BrowserAgnosticTests(unittest.TestCase):
    def setUp(self):
        nbr.invalidate_browser_cache()

    def tearDown(self):
        nbr.invalidate_browser_cache()

    def test_browser_from_prog_id_all_families(self):
        cases = {
            "MSEdgeHTM": "edge",
            "ChromeHTML": "chrome",
            "BraveHTML": "brave",
            "OperaStable": "opera",
            "OperaGXStable": "opera_gx",
            "VivaldiHTM.ABC": "vivaldi",
            "ChromiumHTM": "chromium",
            "FirefoxURL-308046B0AF4A39CB": "firefox",
            "FirefoxDeveloperEditionURL": "firefox_dev",
        }
        for prog_id, expected in cases.items():
            self.assertEqual(nbr.browser_from_prog_id(prog_id), expected)

    def test_discover_browsers_and_cache_invalidation(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            fake_chrome = root / "Google" / "Chrome" / "Application" / "chrome.exe"
            fake_firefox = root / "Mozilla Firefox" / "firefox.exe"
            fake_chrome.parent.mkdir(parents=True, exist_ok=True)
            fake_firefox.parent.mkdir(parents=True, exist_ok=True)
            fake_chrome.write_text("stub", encoding="utf-8")
            fake_firefox.write_text("stub", encoding="utf-8")

            env = {
                "PROGRAMFILES": str(root),
                "PROGRAMFILES(X86)": str(root / "x86"),
                "LOCALAPPDATA": str(root / "local"),
            }
            with mock.patch.object(nbr, "_windows_default_prog_id", return_value="ChromeHTML"), \
                 mock.patch.object(nbr, "_default_handler_executable", return_value=None), \
                 mock.patch.object(nbr, "_windows_app_path_executable", return_value=None), \
                 mock.patch("shutil.which", return_value=None):
                found1 = nbr.discover_browsers(environ=env, use_cache=True)
                keys1 = {b.id for b in found1}
                self.assertIn("chrome", keys1)
                self.assertIn("firefox", keys1)

                # Cached call filters out deleted executable immediately
                fake_firefox.unlink()
                found2 = nbr.discover_browsers(environ=env, use_cache=True)
                self.assertEqual([b.id for b in found2], ["chrome"])

                # After invalidation, re-discovery still sees only chrome
                nbr.invalidate_browser_cache()
                found3 = nbr.discover_browsers(environ=env, use_cache=True)
                keys3 = {b.id for b in found3}
                self.assertIn("chrome", keys3)
                self.assertNotIn("firefox", keys3)

    def test_settings_persistence_and_preferred_selection(self):
        with tempfile.TemporaryDirectory() as tmp:
            base = Path(tmp)
            saved = nbr.save_browser_settings(
                {"preferred_browser": "firefox", "allow_fallback": False},
                base_dir=base,
            )
            self.assertEqual(saved["preferred_browser"], "firefox")
            self.assertFalse(saved["allow_fallback"])

            loaded = nbr.get_browser_settings(base_dir=base)
            self.assertEqual(loaded["preferred_browser"], "firefox")
            self.assertFalse(loaded["allow_fallback"])

    def test_select_candidates_explicit_and_fallback_and_excluded(self):
        with tempfile.TemporaryDirectory() as tmp:
            base = Path(tmp)
            chrome_exe = base / "chrome.exe"
            edge_exe = base / "msedge.exe"
            opera_exe = base / "opera.exe"
            for exe in (chrome_exe, edge_exe, opera_exe):
                exe.write_text("stub", encoding="utf-8")

            fake_detected = [
                nbr.DetectedBrowser("edge", "Microsoft Edge", "chromium", str(edge_exe), "standard_path"),
                nbr.DetectedBrowser("chrome", "Google Chrome", "chromium", str(chrome_exe), "standard_path"),
                nbr.DetectedBrowser("opera", "Opera", "chromium", str(opera_exe), "standard_path"),
            ]
            nbr.save_browser_settings({"preferred_browser": "chrome", "allow_fallback": True}, base_dir=base)

            with mock.patch.object(nbr, "discover_browsers", return_value=fake_detected), \
                 mock.patch.object(nbr, "_windows_default_prog_id", return_value="MSEdgeHTM"):
                candidates = nbr.select_browser_candidates(base_dir=base, environ={})
                self.assertEqual([c.name for c in candidates], ["chrome", "edge", "opera"])

                # Excluded browser is skipped
                candidates_excl = nbr.select_browser_candidates(base_dir=base, environ={}, excluded={"chrome"})
                self.assertEqual([c.name for c in candidates_excl], ["edge", "opera"])

                # With allow_fallback=False, only preferred browser is returned
                nbr.save_browser_settings({"preferred_browser": "chrome", "allow_fallback": False}, base_dir=base)
                candidates_no_fb = nbr.select_browser_candidates(base_dir=base, environ={})
                self.assertEqual([c.name for c in candidates_no_fb], ["chrome"])

    def test_invalid_override_path_raises(self):
        with tempfile.TemporaryDirectory() as tmp:
            with self.assertRaises(FileNotFoundError):
                nbr.select_browser_candidates(
                    base_dir=Path(tmp),
                    environ={"NOVA_BROWSER_PATH": str(Path(tmp) / "missing_browser.exe")},
                )

    def test_missing_browsers_raises_clear_error(self):
        with tempfile.TemporaryDirectory() as tmp:
            with mock.patch.object(nbr, "discover_browsers", return_value=[]):
                with self.assertRaises(FileNotFoundError) as ctx:
                    nbr.detect_browser(base_dir=Path(tmp), environ={})
                self.assertIn("No compatible browser", str(ctx.exception))

    def test_launch_browser_session_fallback_on_launch_failure(self):
        with tempfile.TemporaryDirectory() as tmp:
            base = Path(tmp)
            brave_exe = base / "brave.exe"
            firefox_exe = base / "firefox.exe"
            brave_exe.write_text("stub", encoding="utf-8")
            firefox_exe.write_text("stub", encoding="utf-8")

            fake_detected = [
                nbr.DetectedBrowser("brave", "Brave", "chromium", str(brave_exe), "standard_path"),
                nbr.DetectedBrowser("firefox", "Mozilla Firefox", "firefox", str(firefox_exe), "standard_path"),
            ]

            fake_browser = _FakeBrowser()
            fake_pw = mock.MagicMock()
            fake_pw.chromium.connect_over_cdp.side_effect = RuntimeError("Brave CDP failed")
            fake_pw.chromium.launch_persistent_context.side_effect = RuntimeError("Brave launch failed")
            fake_pw.firefox.launch.return_value = fake_browser
            fake_pw_cm = mock.MagicMock()
            fake_pw_cm.start.return_value = fake_pw

            with mock.patch.object(nbr, "discover_browsers", return_value=fake_detected), \
                 mock.patch("subprocess.Popen"):
                session = nbr.launch_browser_session(
                    lambda: fake_pw_cm,
                    base_dir=base,
                )
                self.assertEqual(session.config.name, "firefox")
                self.assertEqual(session.config.family, "firefox")
                self.assertIsNotNone(session.page)
                session.close()

    def test_browser_session_abstraction_operations(self):
        ctx = _FakeContext()
        browser = _FakeBrowser(ctx)
        page = ctx.pages[0]
        pw = mock.MagicMock()

        cfg = nbr.BrowserConfig(
            name="chrome",
            executable_path="C:/Fake/chrome.exe",
            profile_path="C:/Fake/Profile",
            detected_from="test",
            launch_channel="chrome",
            family="chromium",
            supports_cdp=True,
        )
        session = nbr.BrowserSession(
            playwright_instance=pw,
            context=ctx,
            page=page,
            config=cfg,
        )

        self.assertEqual(session.open_url("https://nova.test"), "https://nova.test")
        session.go_back()
        self.assertEqual(session.page.url, "https://previous.example")
        session.go_forward()
        self.assertEqual(session.page.url, "https://next.example")
        session.reload()
        info = session.inspect_page()
        self.assertEqual(info["title"], "Example")
        self.assertIn("Hello World", session.read_page_content())
        session.click("#submit")
        self.assertTrue(page.locators["#submit"].clicked)
        session.type_text("#input", "hello")
        self.assertEqual(page.locators["#input"].filled_with or page.locators["#input"].typed_with, "hello")
        session.fill_form({"#a": "1", "#b": "2"})
        self.assertEqual(page.locators["#a"].filled_with, "1")
        self.assertEqual(page.locators["#b"].filled_with, "2")
        new_p = session.new_tab("https://tab2.test")
        self.assertEqual(new_p.url, "https://tab2.test")
        self.assertEqual(len(session.list_tabs()), 2)
        self.assertTrue(session.switch_tab(0))
        self.assertEqual(session.screenshot(), b"fake-png")
        session.wait_for_navigation()
        session.close()
        self.assertTrue(ctx.closed)


if __name__ == "__main__":
    unittest.main()
