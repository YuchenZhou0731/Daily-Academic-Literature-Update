"""Citation identity, delivery state and strict JIF threshold regression tests."""
import copy
import datetime as dt
import json
from pathlib import Path
import sys
import tempfile
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parent))
import bibliometrics as metrics
import digest
from test_digest import PROFILE, paper, FakeClient, crossref_item


STAMP = "2026-11-30T00:00:00+00:00"


def registry_entry(**changes):
    return {"journal": "Example Research", "aliases": [], "issns": ["1234-567X"],
            "metric": "JIF", "value": 10.1, "year": dt.datetime.now(dt.timezone.utc).year - 1,
            "verified_at": dt.datetime.now(dt.timezone.utc).date().isoformat(),
            "source_url": "https://example.org/journal-metrics", "source_label": "Fixture publisher", **changes}


class MetricsTests(unittest.TestCase):
    def setUp(self):
        parent = Path(__file__).resolve().parent.parent / ".test-tmp"
        parent.mkdir(exist_ok=True)
        self.temp = tempfile.TemporaryDirectory(dir=parent)
        self.root = Path(self.temp.name)
        self.profile = copy.deepcopy(PROFILE)
        digest.write_json(self.root / "profile.json", self.profile)
        self.store = digest.Store(self.root)

    def tearDown(self):
        self.store.close()
        self.temp.cleanup()

    def test_missing_is_not_zero_and_counts_are_not_reference_list_lengths(self):
        record = digest.crossref_paper({**crossref_item(1), "reference-count": 99, "is-referenced-by-count": 0})
        self.assertEqual(metrics.selected_citation(record)["count"], 0)
        self.assertIsNone(metrics.selected_citation(digest.crossref_paper(crossref_item(1))))
        for invalid in (None, "", "4.2", True, -1, 1.5):
            self.assertEqual(metrics.citation_snapshot("OpenAlex", invalid), {})

    def test_provider_fields_are_preserved_separately(self):
        oa = digest.openalex_paper({"title": "Fixture", "cited_by_count": 8, "primary_location": {"source": {"issn": ["1234567X"]}}})
        sc = digest.scopus_paper({"dc:title": "Fixture", "citedby-count": "3", "prism:issn": "1234567X"})
        self.assertEqual(oa["issns"], ["1234-567X"])
        self.assertEqual(sc["issns"], ["1234-567X"])
        mixed = {"citations": metrics.merge_citations(oa["citations"], sc["citations"])}
        self.assertEqual(metrics.selected_citation(mixed)["count"], 8)
        self.assertEqual(metrics.selected_citation(mixed, "Scopus")["count"], 3)
        self.assertIsNone(metrics.selected_citation(mixed, "Crossref"))

    def test_new_zero_replaces_old_count_without_erasing_other_sources(self):
        old = metrics.citation_snapshot("OpenAlex", 9, "2026-11-28T00:00:00+00:00")
        with self.store.db:
            key = self.store.upsert(paper(citations=old))
            self.store.upsert(paper(citations=metrics.citation_snapshot("OpenAlex", 0, STAMP)))
            self.store.upsert(paper(citations=metrics.citation_snapshot("Crossref", 4, STAMP)))
            self.store.upsert(paper(citations=old))
        self.assertEqual(self.store.get(key)["citations"]["OpenAlex"]["count"], 0)
        self.assertEqual(self.store.get(key)["citations"]["Crossref"]["count"], 4)

    def test_crossref_query_requests_citations_and_issns(self):
        client = FakeClient({("crossref", 1): {"message": {"items": [{**crossref_item(1), "is-referenced-by-count": 5}], "total-results": 1}}})
        batches = list(digest.pages("crossref", "delta", "2026-11-01", "2026-11-30", self.profile["collection"], client))
        self.assertIn("is-referenced-by-count", client.calls[0][2])
        self.assertIn("ISSN", client.calls[0][2])
        self.assertEqual(metrics.selected_citation(batches[0][0][0])["count"], 5)

    def test_jif_identity_year_and_strict_threshold(self):
        entries = metrics.validate_registry({"schema_version": 1, "journals": [registry_entry(value=10), registry_entry(year=dt.datetime.now().year-2, value=20)]})
        item = paper(publication_type="journal-article", issns=["1234-567X"])
        metric = metrics.journal_metric(item, entries)
        self.assertEqual(metric["value"], 10)
        lines = metrics.report_metric_lines({**item, "journal_metric": metric})
        self.assertNotIn("IF > 10", "".join(lines))
        self.assertIn("IF > 10", "".join(metrics.report_metric_lines({**item, "journal_metric": registry_entry(value=10.1)})))
        self.assertIsNone(metrics.journal_metric({**item, "issns": ["9999-9999"]}, entries))
        self.assertIsNone(metrics.journal_metric({**item, "preprint": True}, entries))
        self.assertIsNone(metrics.journal_metric({**item, "publication_type": "proceedings-article"}, entries))
        self.assertIsNone(metrics.journal_metric({**item, "journal": "Example Research Letters", "issns": []}, entries))

    def test_metric_conflicts_and_non_jif_metrics_are_not_used(self):
        entries = metrics.validate_registry({"schema_version": 1, "journals": [registry_entry(value=9), registry_entry(value=11)]})
        self.assertIsNone(metrics.journal_metric(paper(publication_type="review"), entries))
        for changes in ({"metric": "CiteScore"}, {"value": float("nan")}, {"year": "2025"}, {"source_url": "javascript:alert(1)"}, {"verified_at": "2099-01-01"}):
            with self.assertRaises(ValueError):
                metrics.validate_registry({"schema_version": 1, "journals": [registry_entry(**changes)]})

    def test_registry_placeholders_never_become_verified_metrics(self):
        for changes in ({"journal": "xxx"}, {"aliases": ["xxx"]}, {"issns": ["xxx"]}):
            with self.assertRaisesRegex(ValueError, "xxx"):
                metrics.validate_registry({"schema_version": 1, "journals": [registry_entry(**changes)]})

    def test_english_metrics_use_configured_threshold(self):
        item = paper(journal_metric=registry_entry(value=11), citations=metrics.citation_snapshot("OpenAlex", 0, STAMP))
        content = "\n".join(metrics.report_metric_lines(item, "en", 12))
        self.assertIn("Citations: 0", content)
        self.assertIn("Journal impact factor", content)
        self.assertNotIn("IF >", content)
        self.assertIn("IF > 8", "\n".join(metrics.report_metric_lines(item, "en", 8)))

    def test_push_time_uses_sent_delivery_and_archived_analysis_is_immutable(self):
        with self.store.db:
            key = self.store.upsert(paper(publication_type="journal-article"))
            original = {**self.store.get(key), "topics": [{"id": "delta", "label": "Delta"}], "analysis": {"relevance": "Original evidence"}}
            report = {"id": "old", "date": "2026-11-01", "papers": [original]}
            saved = json.dumps(report)
            self.store.db.execute("INSERT INTO digests VALUES (?,?,?,?)", ("old", STAMP, "fixture.md", saved))
            self.store.db.execute("INSERT INTO digest_items VALUES (?,?)", ("old", key))
            self.store.db.execute("INSERT INTO deliveries VALUES (?,?,?,?,?,?)", ("old", "codex", "pending", "", "", STAMP))
            self.store.upsert(paper(publication_type="journal-article", citations=metrics.citation_snapshot("Crossref", 7, STAMP)))
        digest.write_json(self.root / "journal-metrics.json", {"schema_version": 1, "journals": [registry_entry()]})
        current = digest.library_data(self.store, self.profile)["papers"][0]
        self.assertEqual(current["pushed_at"], "")
        with self.store.db:
            self.store.db.execute("UPDATE deliveries SET status='sent'")
        current = digest.library_data(self.store, self.profile)["papers"][0]
        self.assertEqual(current["pushed_at"], STAMP)
        self.assertEqual(current["citation"]["count"], 7)
        self.assertEqual(current["analysis"], original["analysis"])
        self.assertEqual(current["journal_metric"]["value"], 10.1)
        self.assertEqual(self.store.db.execute("SELECT payload FROM digests").fetchone()[0], saved)

    def test_invalid_registry_does_not_block_library_or_assign_zero(self):
        with self.store.db:
            self.store.upsert(paper(publication_type="journal-article"))
        (self.root / "journal-metrics.json").write_text('{"schema_version":1,"journals":[{}]}', encoding="utf-8")
        current = digest.library_data(self.store, self.profile)
        self.assertTrue(current["metrics"]["registry_error"])
        self.assertIsNone(current["papers"][0]["journal_metric"])
        self.assertIsNone(current["papers"][0]["citation"])


if __name__ == "__main__":
    unittest.main()
