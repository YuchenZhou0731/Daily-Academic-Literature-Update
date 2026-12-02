"""Five-section summaries must retain conclusions and truthful reading evidence."""
import copy
import argparse
import contextlib
import io
import json
from pathlib import Path
import sys
import tempfile
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parent))
import digest
import reading
from test_digest import PROFILE, paper


class SummaryTests(unittest.TestCase):
    def setUp(self):
        parent = Path(__file__).resolve().parent.parent / ".test-tmp"
        parent.mkdir(exist_ok=True)
        self.temp = tempfile.TemporaryDirectory(dir=parent)
        self.root = Path(self.temp.name)
        self.profile = copy.deepcopy(PROFILE)
        digest.write_json(self.root / "profile.json", self.profile)
        self.store = digest.Store(self.root)
        with self.store.db:
            self.key = self.store.upsert(paper())
        self.item = {**self.store.get(self.key), "topics": [{"id": "delta", "label": "Fixture"}]}
        self.analysis = {"key": self.key, "title_zh": "测试文献", "relevance": "Related to the configured topic.",
                         "summary_schema": "2", "reading_basis": "abstract", "goal": "Test objective.",
                         "method": "Test method.", "result": "Test observation.", "conclusion": "Test conclusion.",
                         "discussion": "The abstract does not describe external validation."}

    def tearDown(self):
        self.store.close()
        self.temp.cleanup()

    def test_new_summary_retains_five_sections_through_validation(self):
        result = digest.validate_analysis({"papers": [self.item]}, {"papers": [self.analysis]})[self.key]
        self.assertEqual(result.get("conclusion"), "Test conclusion.")
        self.assertEqual(result.get("discussion"), self.analysis["discussion"])
        self.assertEqual(result.get("reading_basis"), "abstract")

    def test_revised_summary_uses_enriched_abstract_without_rewriting_reports(self):
        import summaries
        with contextlib.redirect_stdout(io.StringIO()):
            packet = digest.prepare(self.root, self.profile)
            report = digest.archive(self.root, self.profile, packet)
        original = {path: path.read_bytes() for path in report.parent.iterdir() if path.is_file()}
        enriched = paper()["abstract"] + " Additional source evidence with validation conditions."
        with self.store.db:
            self.store.upsert(paper(abstract=enriched))
        summaries.save(self.store, self.key, self.analysis)
        data = digest.library_data(self.store, self.profile)["papers"][0]
        self.assertEqual(data["presentation"]["sections"]["goal"], self.analysis["goal"])
        self.assertEqual(data["abstract"], enriched)
        self.assertEqual(original, {path: path.read_bytes() for path in original})

    def test_title_only_cannot_gain_an_invented_conclusion_or_discussion(self):
        for field in ("conclusion", "discussion"):
            analysis = {"key": self.key, "title_zh": "测试文献", "relevance": "Tentative title relevance.", field: "Invented content."}
            with self.assertRaises(ValueError):
                digest.validate_analysis({"papers": [{**self.item, "abstract": ""}]}, {"papers": [analysis]})

    def test_fulltext_claim_needs_a_completed_verified_reading(self):
        with self.assertRaises(ValueError):
            digest.validate_analysis({"papers": [self.item]}, {"papers": [{**self.analysis, "reading_basis": "fulltext", "source_sha256": "unverified"}]})

    def test_report_contains_conclusion_discussion_and_small_abstract_notice(self):
        report = {"id": "fixture", "date": "2026-11-30", "pending_after": 0,
                  "coverage": {"queries": []}, "papers": [{**self.item, "analysis": self.analysis}]}
        result = digest.markdown_report(report)
        self.assertIn("研究方法", result)
        self.assertIn("研究结果", result)
        self.assertIn("研究结论", result)
        self.assertIn("不足与讨论", result)
        self.assertIn("<small>未获取全文阅读权限</small>", result)
        self.assertNotIn("摘要报告的结果", result)
        self.assertNotIn("摘要层面的边界", result)

    def test_new_schema_does_not_silently_accept_a_missing_conclusion(self):
        analysis = {key: value for key, value in self.analysis.items() if key != "conclusion"}
        with self.assertRaises(ValueError):
            digest.validate_analysis({"papers": [self.item]}, {"papers": [analysis]})

    def test_access_failure_is_recorded_without_claiming_fulltext_read(self):
        result = reading.execute(argparse.Namespace(reading_action="access", key=self.key, outcome="unavailable",
                                 reason="Publisher returned HTTP 403", source_url="https://example.org/article"), self.root, self.profile)
        self.assertIsInstance(result, dict)
        self.assertEqual(result["access_check"]["outcome"], "unavailable")
        self.assertNotEqual(result["status"], "fulltext-read")

    def test_publisher_pdf_links_are_available_for_selected_paper_reading(self):
        item = digest.openalex_paper({"title": "Fixture", "primary_location": {"landing_page_url": "https://example.org/article"},
                                     "best_oa_location": {"pdf_url": "https://example.org/paper.pdf"}})
        self.assertIn("https://example.org/paper.pdf", item.get("fulltext_urls", []))

    def test_preprint_reading_is_labeled_and_a_changed_source_loses_fulltext_status(self):
        source = self.root / "source.txt"
        source.write_text("Methods: alpha solves beta. Results: gamma increases. Conclusion: delta is supported.", encoding="utf-8")
        reading.attach(self.store, self.key, source)
        entry = reading.queue_entry(self.store, self.key)
        card = {"paper_key": self.key, "source_sha256": entry["source"]["sha256"], "reading_scope": "fulltext",
                "summary_schema": "2", "source_version": "preprint", "conclusion": "Delta is supported.",
                **{field: "Fixture evidence." for field in reading.FIELDS},
                "evidence": [{"field": "method", "locator": "Methods", "support": "alpha solves beta"},
                             {"field": "result", "locator": "Results", "support": "gamma increases"},
                             {"field": "conclusion", "locator": "Conclusion", "support": "delta is supported"}]}
        card_path = self.root / "card.json"
        digest.write_json(card_path, card)
        reading.review(self.store, self.key, card_path)
        data = digest.library_data(self.store, self.profile)["papers"][0]
        self.assertEqual(data["presentation"]["basis"], "fulltext")
        self.assertIn("预印本", data["presentation"]["notice"])
        analyzed = digest.validate_analysis({"papers": [self.item]}, {"papers": [{**self.analysis, "reading_basis": "fulltext", "source_sha256": entry["source"]["sha256"]}]}, self.store)
        self.assertEqual(analyzed[self.key].get("source_version"), "preprint")
        (self.root / entry["source"]["path"]).write_text("Changed source", encoding="utf-8")
        with self.assertRaises(ValueError):
            digest.validate_analysis({"papers": [self.item]}, {"papers": [{**self.analysis, "reading_basis": "fulltext", "source_sha256": entry["source"]["sha256"]}]}, self.store)
        changed = digest.library_data(self.store, self.profile)["papers"][0]
        self.assertNotEqual(changed["presentation"]["basis"], "fulltext")


if __name__ == "__main__":
    unittest.main()
