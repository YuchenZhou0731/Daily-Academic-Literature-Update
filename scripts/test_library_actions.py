"""Manual admission, independent notes and duplicate notification prevention."""
import contextlib
import io
import json
import sqlite3
from pathlib import Path
import sys
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parent))
import digest
import library_tools
import test_library_server as fixtures
from test_digest import paper


class LibraryActions(unittest.TestCase):
    setUp = fixtures.LibraryTests.setUp
    tearDown = fixtures.LibraryTests.tearDown
    request = fixtures.LibraryTests.request

    def search(self, records):
        self.server.searcher = lambda query: {"query": query, "mode": "title", "sources": ["Fixture"], "papers": records}
        status, _, body = self.request("POST", "/api/search", {"query": "paper title"})
        self.assertEqual(status, 200, body)
        return json.loads(body)["results"]

    def test_search_is_readonly_and_import_is_idempotent(self):
        results = self.search([paper(3)])
        store = digest.Store(self.root)
        self.assertEqual(store.db.execute("SELECT COUNT(*) FROM papers").fetchone()[0], 2)
        store.close()
        request = {"result_id": results[0]["result_id"]}
        status, _, body = self.request("POST", "/api/import", request)
        self.assertEqual(status, 200, body)
        first = json.loads(body)
        self.assertTrue(first["added"])
        status, _, body = self.request("POST", "/api/import", request)
        self.assertEqual(status, 200, body)
        self.assertFalse(json.loads(body)["added"])
        self.assertEqual(json.loads(body)["key"], first["key"])
        store = digest.Store(self.root)
        self.assertEqual(store.db.execute("SELECT COUNT(*) FROM papers").fetchone()[0], 3)
        self.assertNotIn(first["key"], [item["key"] for item in store.candidates(self.profile)])
        self.assertEqual(len(store.candidates(self.profile)), 2)
        store.close()

    def test_existing_doi_is_promoted_without_losing_notes(self):
        status, _, body = self.request("POST", "/api/note", {"key": self.keys[0], "text": "Personal observation", "revision": 0})
        self.assertEqual(status, 200, body)
        results = self.search([paper(1, doi="HTTPS://DOI.ORG/10.1234/PAPER.1")])
        self.assertTrue(results[0]["in_library"])
        self.assertEqual(results[0]["existing_key"], self.keys[0])
        status, _, body = self.request("POST", "/api/import", {"result_id": results[0]["result_id"]})
        self.assertEqual(status, 200, body)
        self.assertFalse(json.loads(body)["added"])
        _, _, body = self.request("GET", "/api/library")
        record = next(item for item in json.loads(body)["papers"] if item["key"] == self.keys[0])
        self.assertEqual(record["note"]["text"], "Personal observation")

    def test_notes_persist_and_stale_edits_do_not_overwrite(self):
        value = "First line\n<script>window.bad=true</script>\n中文备注"
        status, _, body = self.request("POST", "/api/note", {"key": self.keys[0], "text": value, "revision": 0})
        self.assertEqual(status, 200, body)
        self.assertEqual(json.loads(body)["note"]["revision"], 1)
        status, _, body = self.request("POST", "/api/note", {"key": self.keys[0], "text": "Stale overwrite", "revision": 0})
        self.assertEqual(status, 409, body)
        _, _, body = self.request("GET", "/api/library")
        data = json.loads(body)
        record = next(item for item in data["papers"] if item["key"] == self.keys[0])
        self.assertEqual(record["note"]["text"], value)
        self.assertTrue(record["in_library"])
        self.assertEqual(data["counts"]["library"], 1)
        self.assertEqual(data["counts"]["candidates"], 1)
        self.assertEqual(data["learning"]["favorite_count"], 0)

    def test_stale_packet_cannot_push_a_manually_added_paper(self):
        with contextlib.redirect_stdout(io.StringIO()):
            packet = digest.prepare(self.root, self.profile, selected_keys=[self.keys[0]])
        result = self.search([paper(1)])[0]
        status, _, body = self.request("POST", "/api/import", {"result_id": result["result_id"]})
        self.assertEqual(status, 200, body)
        with self.assertRaises(ValueError):
            digest.archive(self.root, self.profile, packet)
        store = digest.Store(self.root)
        self.assertEqual(store.db.execute("SELECT COUNT(*) FROM deliveries").fetchone()[0], 0)
        store.close()

    def test_new_routes_require_the_library_session_and_reject_unknown_results(self):
        for route in ("/api/search", "/api/import", "/api/note"):
            self.assertEqual(self.request("POST", route, {"query": "example"}, authorized=False)[0], 403)
        status, _, body = self.request("POST", "/api/import", {"result_id": "not-a-server-result"})
        self.assertEqual(status, 400, body)

    def test_favorited_candidates_remain_known_after_unstarring(self):
        self.request("POST", "/api/favorite", {"key": self.keys[0], "starred": True})
        self.request("POST", "/api/favorite", {"key": self.keys[0], "starred": False})
        store = digest.Store(self.root)
        try:
            self.assertNotIn(self.keys[0], [item["key"] for item in store.candidates(self.profile)])
        finally:
            store.close()

    def test_note_response_keeps_its_own_revision_when_another_connection_writes_after_commit(self):
        root = self.root
        key = self.keys[0]
        class InterleavedConnection(sqlite3.Connection):
            triggered = False
            def __exit__(connection, kind, value, traceback):
                result = super().__exit__(kind, value, traceback)
                if kind is None and not connection.triggered:
                    connection.triggered = True
                    with contextlib.closing(sqlite3.connect(root / "state.sqlite3")) as other, other:
                        other.execute("UPDATE paper_notes SET text='Second writer',revision=2 WHERE paper_key=?", (key,))
                return result
        store = digest.Store(root)
        store.db.close()
        store.db = sqlite3.connect(root / "state.sqlite3", factory=InterleavedConnection)
        store.db.row_factory = sqlite3.Row
        try:
            response = library_tools.save_note(store, key, "First writer", 0)
            self.assertEqual(response["note"]["text"], "First writer")
            self.assertEqual(response["note"]["revision"], 1)
            self.assertEqual(library_tools.note_for(store, key)["text"], "Second writer")
            with self.assertRaises(library_tools.NoteConflict):
                library_tools.save_note(store, key, "First writer", response["note"]["revision"])
        finally:
            store.close()


if __name__ == "__main__":
    unittest.main()
