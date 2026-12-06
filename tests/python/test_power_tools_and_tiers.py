"""Unit & integration tests for Tier 1 & Tier 2 Power Tools, Code Indexer, Preview Server & Exports."""
import os
import shutil
import tempfile
import unittest
from pathlib import Path

os.environ["NOVA_TEST_MODE"] = "1"

from nova_agents.code_indexer import index_workspace, search_codebase
from nova_agents.power_tools import (
    add_watcher,
    analyze_directory,
    compose_email_draft,
    delete_watcher,
    export_chat_bytes,
    fetch_and_digest_url,
    generate_vector_art_svg,
    get_or_create_remote_pin,
    get_preview_info,
    get_remote_lockout_remaining,
    get_system_health_and_doctor,
    git_status_summary,
    list_watchers,
    organize_folder,
    reset_remote_pin_rate_limit,
    serve_preview_file,
    undo_action,
    verify_remote_pin,
)
from nova_agents.security_helpers import (
    check_local_request_security,
    resolve_runtime_db,
    serve_static_dist_file,
)


class PowerToolsAndTiersTest(unittest.TestCase):
    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp(prefix="nova_pt_test_"))
        self.db_path = self.tmp / "power_tools.sqlite3"

    def tearDown(self):
        shutil.rmtree(self.tmp, ignore_errors=True)

    def test_chat_exports_all_formats(self):
        chat = {
            "id": "chat-exp-1",
            "title": "Quantum & Architecture Plan",
            "messages": [
                {"role": "user", "content": "Explain NOVA architecture"},
                {"role": "assistant", "content": "## NOVA Architecture\n\n- Router + Planner + Specialists\n\n**Summary:** Ready."},
            ],
        }
        pdf_bytes, pdf_mime, pdf_name = export_chat_bytes(chat, "pdf")
        self.assertTrue(pdf_bytes.startswith(b"%PDF"))
        self.assertEqual(pdf_mime, "application/pdf")
        self.assertTrue(pdf_name.endswith(".pdf"))

        docx_bytes, docx_mime, docx_name = export_chat_bytes(chat, "docx")
        self.assertTrue(docx_bytes.startswith(b"PK"))
        self.assertTrue(docx_name.endswith(".docx"))

        pptx_bytes, pptx_mime, pptx_name = export_chat_bytes(chat, "pptx")
        self.assertTrue(pptx_bytes.startswith(b"PK"))
        self.assertTrue(pptx_name.endswith(".pptx"))

        md_bytes, _, md_name = export_chat_bytes(chat, "md")
        self.assertIn(b"# Quantum & Architecture Plan", md_bytes)
        self.assertTrue(md_name.endswith(".md"))

        html_bytes, _, html_name = export_chat_bytes(chat, "html")
        self.assertIn(b"<!DOCTYPE html>", html_bytes)
        self.assertTrue(html_name.endswith(".html"))

    def test_file_organizer_and_undo_ledger(self):
        folder = self.tmp / "messy_downloads"
        folder.mkdir()
        (folder / "invoice.pdf").write_text("pdf", encoding="utf-8")
        (folder / "avatar.png").write_text("png", encoding="utf-8")
        (folder / "script.py").write_text("print(1)", encoding="utf-8")

        analysis = analyze_directory(folder)
        self.assertTrue(analysis["ok"])
        self.assertEqual(analysis["file_count"], 3)

        preview = organize_folder(folder, dry_run=True, db_path=self.db_path)
        self.assertEqual(preview["planned_count"], 3)
        self.assertTrue((folder / "invoice.pdf").exists())

        result = organize_folder(folder, dry_run=False, db_path=self.db_path)
        self.assertTrue(result["ok"])
        self.assertEqual(result["moved_count"], 3)
        self.assertTrue((folder / "Documents" / "invoice.pdf").exists())
        self.assertTrue((folder / "Images" / "avatar.png").exists())

        reverted = undo_action(result["undo_id"], db_path=self.db_path)
        self.assertTrue(reverted["ok"])
        self.assertEqual(reverted["reverted_count"], 3)
        self.assertTrue((folder / "invoice.pdf").exists())

    def test_code_indexer_fts5(self):
        repo = self.tmp / "repo"
        repo.mkdir()
        (repo / "billing.py").write_text(
            "def calculate_invoice_total(items):\n    return sum(items)\n",
            encoding="utf-8",
        )
        index_db = self.tmp / "idx.sqlite3"
        stats = index_workspace(repo, db_path=index_db)
        self.assertTrue(stats["ok"])
        self.assertEqual(stats["indexed_files"], 1)
        hits = search_codebase("calculate_invoice_total", db_path=index_db)
        self.assertEqual(len(hits), 1)
        self.assertEqual(hits[0]["path"], "billing.py")

    def test_preview_server_and_traversal_block(self):
        ws = self.tmp / "ws"
        site = ws / "generated_website"
        site.mkdir(parents=True)
        (site / "index.html").write_text("<html><body><h1>Hi</h1></body></html>", encoding="utf-8")

        info = get_preview_info(ws)
        self.assertTrue(info["available"])

        status, raw, mime = serve_preview_file("index.html", workspace_root=ws)
        self.assertEqual(status, 200)
        self.assertIn("text/html", mime)
        self.assertIn(b"nova-preview-error", raw)

        bad_status, _, _ = serve_preview_file("../../secret.txt", workspace_root=ws)
        self.assertEqual(bad_status, 403)

    def test_system_doctor_git_email_remote_watchers_svg(self):
        doc = get_system_health_and_doctor(include_processes=False)
        self.assertTrue(doc["ok"])
        self.assertGreater(doc["total_gb"], 0)

        gs = git_status_summary(Path.cwd())
        self.assertTrue(gs["ok"])
        self.assertIn("branch", gs)

        email = compose_email_draft("alex@example.com", "Hello", "Test body")
        self.assertIn("mailto:alex%40example.com", email["mailto_url"])
        self.assertIn("mail.google.com", email["gmail_url"])

        pin_info = get_or_create_remote_pin(db_path=self.db_path)
        self.assertEqual(len(pin_info["pin"]), 6)
        self.assertTrue(verify_remote_pin(pin_info["pin"], db_path=self.db_path))
        self.assertFalse(verify_remote_pin("000000", db_path=self.db_path))

        art = generate_vector_art_svg("Quantum Nexus")
        self.assertIn("<svg", art["svg"])

    def test_security_ssrf_path_and_svg_sanitization(self):
        # 1. SSRF protection blocks loopback / metadata / file schemes
        for bad_url in (
            "http://127.0.0.1:8000/api/chats",
            "http://localhost:5173/",
            "http://169.254.169.254/latest/meta-data/",
            "file:///C:/Windows/win.ini",
        ):
            res = fetch_and_digest_url(bad_url)
            self.assertFalse(res["ok"], f"Should have blocked unsafe URL: {bad_url}")

        # 2. Protected system directory organize/analyze blocked
        sys_dir = Path("C:/Windows")
        if sys_dir.exists():
            self.assertFalse(analyze_directory(sys_dir)["ok"])
            self.assertFalse(organize_folder(sys_dir, dry_run=True, db_path=self.db_path)["ok"])

        # 3. SVG accent attribute injection sanitized
        injected = generate_vector_art_svg("<script>alert(1)</script>", accent="' onclick='alert(1)")
        self.assertNotIn("<script>", injected["svg"])
        self.assertNotIn("onclick=", injected["svg"])
        self.assertIn("stop-color='#58776c'", injected["svg"])

    def test_security_helpers_pin_lockout_csrf_and_static_dist(self):
        reset_remote_pin_rate_limit()
        try:
            get_or_create_remote_pin(db_path=self.db_path)
            for _ in range(5):
                self.assertFalse(verify_remote_pin("000000", db_path=self.db_path))
            self.assertGreater(get_remote_lockout_remaining(), 0)
            pin = get_or_create_remote_pin(db_path=self.db_path)["pin"]
            self.assertFalse(verify_remote_pin(pin, db_path=self.db_path))
        finally:
            reset_remote_pin_rate_limit()

        # CSRF & DNS-rebinding guards
        ok, st, _ = check_local_request_security("POST", "/api/system/action", {"Origin": "https://evil.com", "Host": "127.0.0.1:8000"})
        self.assertFalse(ok)
        self.assertEqual(st, 403)
        ok_dns, st_dns, _ = check_local_request_security("GET", "/api/chats", {"Host": "evil.attacker.com:8000"})
        self.assertFalse(ok_dns)
        self.assertEqual(st_dns, 403)
        ok_good, _, _ = check_local_request_security("POST", "/api/reminders", {"Origin": "http://localhost:5173", "Content-Type": "application/json", "Host": "127.0.0.1:8000"})
        self.assertTrue(ok_good)

        # Static dist serving + traversal guard + runtime DB migration
        dist = self.tmp / "dist"
        dist.mkdir()
        (dist / "index.html").write_text("<html>NOVA</html>", encoding="utf-8")
        st_code, raw, _, _ = serve_static_dist_file("/", dist)
        self.assertEqual(st_code, 200)
        self.assertIn(b"NOVA", raw)
        trav_code, _, _, _ = serve_static_dist_file("../../win.ini", dist)
        self.assertEqual(trav_code, 403)

        legacy_root = self.tmp / "root"
        legacy_root.mkdir()
        (legacy_root / "nova_demo.sqlite3").write_text("sqlite-stub", encoding="utf-8")
        migrated = resolve_runtime_db("nova_demo.sqlite3", legacy_root)
        self.assertTrue(migrated.exists())
        self.assertEqual(migrated.parent.name, "runtime")


if __name__ == "__main__":
    unittest.main()
