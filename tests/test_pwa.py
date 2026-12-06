"""Installable shell: service worker scope, cache policy and what the worker may store."""
from __future__ import annotations

import json
from pathlib import Path
import re
import tempfile
import unittest

from cryptography.fernet import Fernet
from fastapi.testclient import TestClient

from app.config import Settings
from app.main import STATIC, create_app, service_worker_shell


class ProgressiveWebAppTests(unittest.TestCase):
    def setUp(self):
        self.directory = tempfile.TemporaryDirectory()
        settings = Settings(data_dir=Path(self.directory.name), secret_key=Fernet.generate_key().decode(),
                            setup_token="s" * 40, app_url="http://testserver", demo=True,
                            min_poll_seconds=1, worker_enabled=False)
        self.client = TestClient(create_app(settings))
        self.client.__enter__()

    def tearDown(self):
        self.client.__exit__(None, None, None)
        self.directory.cleanup()

    def test_service_worker_is_served_from_root_with_build_stamp(self):
        response = self.client.get("/sw.js")
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.headers["service-worker-allowed"], "/")
        self.assertEqual(response.headers["cache-control"], "no-cache")
        self.assertTrue(response.headers["content-type"].startswith("text/javascript"))
        self.assertIn("default-src 'self'", response.headers["content-security-policy"])
        self.assertNotIn("__BUILD__", response.text)
        self.assertRegex(response.text, r'const BUILD = "[0-9a-f]{16}";')

    def test_service_worker_never_handles_private_routes(self):
        source = (STATIC / "sw.js").read_text(encoding="utf-8")
        self.assertIn("const NEVER = /^\\/(api|calendar)\\//;", source)
        self.assertIn('if (request.method !== "GET") return;', source)
        self.assertIn("url.origin !== self.location.origin", source)
        # Nothing the worker caches at runtime: only the precache list is ever written.
        self.assertEqual(source.count("cache.put("), 0)
        self.assertEqual(source.count("cache.addAll("), 1)
        for path in service_worker_shell(source):
            self.assertFalse(path.startswith(("/api/", "/calendar/")), path)

    def test_precache_lists_every_shell_module_and_existing_files_only(self):
        shell = service_worker_shell((STATIC / "sw.js").read_text(encoding="utf-8"))
        self.assertEqual(len(shell), len(set(shell)))
        for path in shell:
            file = STATIC / "index.html" if path == "/" else STATIC / path.removeprefix("/static/")
            self.assertTrue(file.is_file(), path)
        modules = {"/static/" + path.relative_to(STATIC).as_posix() for path in (STATIC / "js").rglob("*.js")}
        stylesheets = {"/static/" + path.relative_to(STATIC).as_posix() for path in (STATIC / "css").glob("*.css")}
        self.assertEqual(modules - set(shell), set(), "add new modules to the service worker shell")
        self.assertEqual(stylesheets - set(shell), set())

    def test_index_references_only_files_that_exist(self):
        index = (STATIC / "index.html").read_text(encoding="utf-8")
        self.assertNotIn("<script>", index)
        self.assertNotIn("style=", index)
        for path in re.findall(r'(?:href|src)="(/static/[^"?#]+)"', index):
            self.assertTrue((STATIC / path.removeprefix("/static/")).is_file(), path)

    def test_manifest_is_installable(self):
        response = self.client.get("/static/manifest.webmanifest")
        self.assertEqual(response.status_code, 200)
        manifest = json.loads(response.text)
        self.assertEqual(manifest["id"], "/")
        self.assertEqual(manifest["start_url"], "/")
        self.assertEqual(manifest["scope"], "/")
        self.assertEqual(manifest["display"], "standalone")
        purposes = {(icon["sizes"], icon.get("purpose", "any")) for icon in manifest["icons"]}
        self.assertIn(("192x192", "any"), purposes)
        self.assertIn(("512x512", "any"), purposes)
        self.assertIn(("512x512", "maskable"), purposes)
        for icon in manifest["icons"]:
            self.assertTrue((STATIC / icon["src"].removeprefix("/static/")).is_file(), icon["src"])

    def test_cache_headers_keep_private_responses_out_of_http_caches(self):
        self.assertEqual(self.client.get("/").headers["cache-control"], "no-store")
        self.assertEqual(self.client.get("/api/auth/status").headers["cache-control"], "no-store")
        self.assertEqual(self.client.get("/static/js/main.js").headers["cache-control"], "no-cache")
        self.assertEqual(self.client.get("/static/css/tokens.css").headers["cache-control"], "no-cache")
        self.assertEqual(self.client.get("/static/fonts/onest-latin.woff2").headers["cache-control"], "public, max-age=604800")

    def test_browser_storage_holds_only_preferences(self):
        keys = set()
        for path in (STATIC / "js").rglob("*.js"):
            text = path.read_text(encoding="utf-8")
            self.assertNotIn("sessionStorage", text, path)
            self.assertNotIn("indexedDB", text, path)
            self.assertNotIn("document.cookie", text, path)
            keys.update(re.findall(r'"(autobook\.[A-Za-z]+)"', text))
        self.assertEqual(keys, {"autobook.theme", "autobook.facilityMap", "autobook.badge"})


if __name__ == "__main__":
    unittest.main()
