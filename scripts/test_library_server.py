"""Loopback-only integration tests for actual favorite persistence."""
import copy
import contextlib
import http.client
import io
import json
from pathlib import Path
import sys
import tempfile
import threading
import unittest
from concurrent.futures import ThreadPoolExecutor
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parent))
import digest
import favorites
import library_server
from test_digest import PROFILE, paper


class LibraryTests(unittest.TestCase):
    def setUp(self):
        parent = Path(__file__).resolve().parent.parent / ".test-tmp"
        parent.mkdir(exist_ok=True)
        self.temp = tempfile.TemporaryDirectory(dir=parent)
        self.root = Path(self.temp.name)
        self.profile = copy.deepcopy(PROFILE)
        self.profile["collection"]["contact_email"] = "private-fixture@example.org"
        digest.write_json(self.root / "profile.json", self.profile)
        store = digest.Store(self.root)
        with store.db:
            self.keys = [store.upsert(paper(number)) for number in (1, 2)]
        store.close()
        self.server = library_server.LibraryServer(self.root, 0)
        self.thread = threading.Thread(target=self.server.serve_forever, kwargs={"poll_interval": 0.05}, daemon=True)
        self.thread.start()

    def tearDown(self):
        self.server.shutdown()
        self.server.server_close()
        self.thread.join(2)
        self.temp.cleanup()

    def request(self, method, path, body=None, authorized=True, extra=None):
        connection = http.client.HTTPConnection("127.0.0.1", self.server.server_port, timeout=10)
        headers = {"Content-Type": "application/json"}
        if authorized:
            headers["X-Library-Token"] = self.server.token
        headers.update(extra or {})
        try:
            connection.request(method, path, body=json.dumps(body) if body is not None else None, headers=headers)
            response = connection.getresponse()
            return response.status, dict(response.getheaders()), response.read().decode("utf-8")
        finally:
            connection.close()

    def test_authenticated_star_and_unstar_survive_new_connections(self):
        status, _, body = self.request("POST", "/api/favorite", {"key": self.keys[0], "starred": True})
        self.assertEqual(status, 200)
        self.assertTrue(json.loads(body)["starred"])
        _, _, body = self.request("GET", "/api/state")
        self.assertEqual([item["key"] for item in json.loads(body)["favorites"]], self.keys[:1])
        store = digest.Store(self.root)
        self.assertEqual(favorites.active_favorites(store)[0]["key"], self.keys[0])
        store.close()
        self.request("POST", "/api/favorite", {"key": self.keys[0], "starred": False})
        _, _, body = self.request("GET", "/api/state")
        self.assertEqual(json.loads(body)["learning"]["favorite_count"], 0)

    def test_missing_token_wrong_origin_and_wrong_host_are_rejected(self):
        payload = {"key": self.keys[0], "starred": True}
        self.assertEqual(self.request("POST", "/api/favorite", payload, authorized=False)[0], 403)
        self.assertEqual(self.request("POST", "/api/favorite", payload, extra={"Origin": "https://unrelated.example"})[0], 403)
        self.assertEqual(self.request("POST", "/api/favorite", payload, extra={"Host": "unrelated.example"})[0], 403)
        _, _, body = self.request("GET", "/api/state")
        self.assertEqual(json.loads(body)["favorites"], [])

    def test_unknown_files_and_profile_are_not_served(self):
        for path in ("/profile.json", "/../profile.json", "/.credentials/openalex-api-key.dpapi"):
            self.assertEqual(self.request("GET", path)[0], 404)
        status, headers, body = self.request("GET", "/")
        self.assertEqual(status, 200)
        self.assertEqual(headers["Referrer-Policy"], "no-referrer")
        self.assertNotIn("Access-Control-Allow-Origin", headers)
        self.assertNotIn("private-fixture@example.org", body)
        self.assertNotIn("__LIBRARY_TOKEN__", body)

    def test_concurrent_explicit_stars_are_not_lost(self):
        with ThreadPoolExecutor(max_workers=2) as pool:
            results = list(pool.map(lambda key: self.request("POST", "/api/favorite", {"key": key, "starred": True}), self.keys))
        self.assertTrue(all(result[0] == 200 for result in results))
        _, _, body = self.request("GET", "/api/state")
        self.assertEqual({item["key"] for item in json.loads(body)["favorites"]}, set(self.keys))
        self.assertEqual(json.loads(body)["learning"]["favorite_count"], 2)

    def test_learning_ignore_is_explicit_and_reversible(self):
        _, _, body = self.request("POST", "/api/favorite", {"key": self.keys[0], "starred": True})
        term = json.loads(body)["learning"]["terms"][0]["term"]
        status, _, body = self.request("POST", "/api/learning/ignore", {"term": term})
        self.assertEqual(status, 200)
        self.assertIn(digest.normalized(term), json.loads(body)["learning"]["ignored_terms"])
        _, _, body = self.request("POST", "/api/learning/restore", {"term": term})
        self.assertEqual(json.loads(body)["learning"]["ignored_terms"], [])

    def test_library_data_reflects_current_stars_without_rewriting_reports(self):
        self.request("POST", "/api/favorite", {"key": self.keys[0], "starred": True})
        _, _, body = self.request("GET", "/api/library")
        data = json.loads(body)
        self.assertEqual([p["key"] for p in data["papers"] if p["starred"]], self.keys[:1])
        self.assertEqual(data["configured_topics"], [{"id": "delta", "label": "测试主题甲"}])
        self.assertFalse((self.root / "reports").exists())

    def test_startup_reuses_an_existing_service_and_disabled_mode_does_not_spawn(self):
        with patch.object(library_server.subprocess, "Popen") as spawn:
            self.assertIsNone(library_server.ensure_running(self.root, self.profile))
            self.profile["library"] = {"interactive": True}
            with patch.object(library_server, "live_info", return_value={"url": "local-fixture"}):
                self.assertEqual(library_server.ensure_running(self.root, self.profile)["url"], "local-fixture")
            spawn.assert_not_called()

    def test_digest_link_focuses_the_actual_report_papers(self):
        digest.write_json(self.root / "library-server.json", self.server.info())
        with contextlib.redirect_stdout(io.StringIO()):
            packet = digest.prepare(self.root, self.profile, selected_keys=self.keys[:1])
            report_path = digest.archive(self.root, self.profile, packet)
        report = digest.load_json(report_path.with_suffix(".json"))
        self.assertIn("?digest=" + report["id"], report_path.with_suffix(".html").read_text(encoding="utf-8"))
        status, _, body = self.request("GET", "/api/library?digest=" + report["id"])
        self.assertEqual(status, 200)
        data = json.loads(body)
        self.assertEqual([item["key"] for item in data["papers"]], self.keys[:1])
        self.assertEqual(data["focused_digest"]["id"], report["id"])


if __name__ == "__main__":
    unittest.main()
