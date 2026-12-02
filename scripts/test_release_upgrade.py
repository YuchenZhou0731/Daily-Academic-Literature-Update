"""Legacy membership migration and configurable summary compatibility."""
import contextlib
import copy
import io
from pathlib import Path
import sys
import tempfile
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parent))
import configuration
import digest
from test_digest import PROFILE, paper


class UpgradeTests(unittest.TestCase):
    def setUp(self):
        parent = Path(__file__).resolve().parent.parent / ".test-tmp"
        parent.mkdir(exist_ok=True)
        self.temp = tempfile.TemporaryDirectory(dir=parent)
        self.root = Path(self.temp.name)
        self.profile = copy.deepcopy(PROFILE)
        digest.write_json(self.root / "profile.json", self.profile)

    def tearDown(self):
        self.temp.cleanup()

    def test_legacy_visible_records_migrate_once_without_admitting_raw_cache(self):
        store = digest.Store(self.root)
        with store.db:
            visible, cached, next_record = [store.upsert(paper(number)) for number in range(3)]
            store.db.execute("PRAGMA user_version=0")
        before = store.get(visible)
        store.close()
        digest.write_json(self.root / "library/library.json", {"papers": [{"key": visible}, {"key": "missing"}]})
        store = digest.Store(self.root)
        self.assertEqual(store.get(visible), before)
        self.assertEqual({p["key"] for p in store.candidates(self.profile)}, {cached, next_record})
        store.close()
        digest.write_json(self.root / "library/library.json", {"papers": [{"key": next_record}]})
        store = digest.Store(self.root)
        self.assertEqual({p["key"] for p in store.candidates(self.profile)}, {cached, next_record})
        self.assertEqual(store.db.execute("SELECT COUNT(*) FROM papers").fetchone()[0], 3)
        store.close()

    def test_legacy_favorites_and_reading_queue_remain_known_without_snapshot(self):
        store = digest.Store(self.root)
        with store.db:
            starred, queued = [store.upsert(paper(number)) for number in range(2)]
            store.db.execute("INSERT INTO paper_favorites VALUES (?,0,?)", (starred, digest.now()))
            store.db.execute("INSERT INTO reading_queue VALUES (?,'queued','{}',?)", (queued, digest.now()))
            store.db.execute("PRAGMA user_version=0")
        store.close()
        store = digest.Store(self.root)
        self.assertEqual(store.candidates(self.profile), [])
        self.assertEqual(store.db.execute("SELECT COUNT(*) FROM library_items").fetchone()[0], 2)
        store.close()

    def test_new_automatic_reading_queue_does_not_admit_recommendation(self):
        import reading
        store = digest.Store(self.root)
        with store.db:
            key = store.upsert(paper())
        reading.add(store, key)
        store.close()
        store = digest.Store(self.root)
        self.assertEqual([p["key"] for p in store.candidates(self.profile)], [key])
        store.close()

    def test_summary_policy_is_configurable_in_prepared_packet(self):
        profile = {**self.profile, "language": "en", "summary": {"fulltext_first": False, "max_access_routes_per_paper": 2}}
        configuration.validate_profile(profile)
        with contextlib.redirect_stdout(io.StringIO()):
            packet = digest.load_json(digest.prepare(self.root, profile))
        self.assertFalse(packet["summary_policy"]["fulltext_first"])
        self.assertEqual(packet["summary_policy"]["max_access_routes_per_paper"], 2)
        self.assertEqual(packet["summary_policy"]["abstract_notice"], "Full text was not obtained")
        for invalid in ({"fulltext_first": "false"}, {"max_access_routes_per_paper": 0}):
            with self.assertRaises(ValueError):
                configuration.validate_profile({**profile, "summary": invalid})

    def test_english_five_section_report_keeps_localized_title_and_threshold(self):
        item = {**paper(), "key": "fixture", "topics": [{"id": "delta", "label": "Fixture"}]}
        entry = {"key": "fixture", "title_local": "Localized title", "relevance": "Relevance", "summary_schema": "2", "reading_basis": "abstract",
                 "goal": "Objective text", "method": "Method text", "result": "Result text", "conclusion": "Conclusion text", "discussion": "Discussion text"}
        analysis = digest.validate_analysis({"papers": [item]}, {"papers": [entry]})["fixture"]
        report = {"id": "fixture", "date": "2026-01-01", "language": "en", "pending_after": 0, "coverage": {"queries": []},
                  "high_impact_threshold": 15, "papers": [{**item, "analysis": analysis}]}
        result = digest.markdown_report(report)
        for text in ("Localized title", "Research conclusion", "Limitations and discussion", "<small>Full text was not obtained</small>"):
            self.assertIn(text, result)
        self.assertNotIn("Abstract-reported findings", result)


if __name__ == "__main__":
    unittest.main()
