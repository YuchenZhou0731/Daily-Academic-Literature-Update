"""Verify metadata identity, query encoding and explicit source failures."""
from pathlib import Path
import sys
import urllib.error
import urllib.parse
import unittest
import copy
import tempfile

sys.path.insert(0, str(Path(__file__).resolve().parent))
from library_tools import search_papers, workspace_search, SearchError, register
import digest
from test_digest import PROFILE, paper


class SearchMetadataTests(unittest.TestCase):
    def test_doi_url_tracking_parameters_do_not_change_identity(self):
        def source(url):
            self.assertEqual(urllib.parse.unquote(url), "https://api.crossref.org/works/10.1234/example")
            return {"message": {"DOI": "10.1234/EXAMPLE", "title": ["Exact paper"]}}
        result = search_papers("https://doi.org/10.1234%2FEXAMPLE?utm_source=test#cite", source)
        self.assertEqual(result["mode"], "doi")
        self.assertEqual(result["papers"][0]["doi"], "10.1234/example")

    def test_title_query_is_encoded_and_duplicate_results_are_collapsed(self):
        def source(url):
            query = urllib.parse.parse_qs(urllib.parse.urlsplit(url).query)
            self.assertEqual(query["query.bibliographic"], ["中文 title & validation"])
            item = {"DOI": "10.1234/example", "title": ["Exact paper"]}
            return {"message": {"items": [item, item]}}
        result = search_papers("中文 title & validation", source)
        self.assertEqual(len(result["papers"]), 1)

    def test_datacite_fallback_preserves_preprint_and_year_precision(self):
        def source(url):
            if "crossref" in url:
                raise urllib.error.HTTPError(url, 404, "Not found", {}, None)
            return {"data": {"attributes": {"doi": "10.48550/arxiv.1234.56789", "titles": [{"title": "Example preprint"}],
                              "publicationYear": 2025, "publisher": "arXiv", "types": {"resourceType": "Preprint"},
                              "creators": [{"name": "Example Author"}], "url": "https://arxiv.org/abs/1234.56789"}}}
        result = search_papers("10.48550/arxiv.1234.56789", source)
        self.assertTrue(result["papers"][0]["preprint"])
        self.assertEqual(result["papers"][0]["published"], "2025")
        self.assertEqual(result["papers"][0]["date_precision"], "year")

    def test_rate_limit_is_an_error_not_an_empty_search(self):
        def source(url):
            raise urllib.error.HTTPError(url, 429, "Limited", {}, None)
        with self.assertRaisesRegex(SearchError, "429"):
            search_papers("paper title", source)

    def test_unrelated_web_urls_are_not_fetched(self):
        with self.assertRaises(ValueError):
            search_papers("http://127.0.0.1/private", lambda url: self.fail("Unexpected fetch"))

    def test_supplemented_title_results_are_not_hidden_behind_the_first_provider(self):
        parent = Path(__file__).resolve().parent.parent / ".test-tmp"
        parent.mkdir(exist_ok=True)
        with tempfile.TemporaryDirectory(dir=parent) as temp:
            root = Path(temp)
            profile = copy.deepcopy(PROFILE)
            profile["sources"].append("openalex")
            profile["credentials"] = {"openalex": {"file": ".credentials/fixture.dpapi"}}
            digest.write_json(root / "profile.json", profile)
            base = lambda query: {"query": query, "mode": "title", "sources": ["Crossref"], "papers": [paper(i) for i in range(8)]}
            extra = lambda *_: [paper(9, title="Exact target title"), paper(10, title="A related target title")]
            result = workspace_search(root, "Exact target title", base, extra)
            self.assertEqual(result["papers"][0]["title"], "Exact target title")
            self.assertEqual(len(result["papers"]), 10)
            self.assertEqual(result["sources"], ["Crossref", "OpenAlex"])

    def test_known_library_title_is_found_when_external_index_has_no_record(self):
        parent = Path(__file__).resolve().parent.parent / ".test-tmp"
        parent.mkdir(exist_ok=True)
        with tempfile.TemporaryDirectory(dir=parent) as temp:
            root = Path(temp)
            digest.write_json(root / "profile.json", PROFILE)
            store = digest.Store(root)
            with store.db:
                key = store.upsert(paper(title="A known exact title"))
                register(store, key)
            store.close()
            result = workspace_search(root, "A known exact title", lambda _: self.fail("Existing record unnecessarily queried externally"))
            self.assertEqual(result["papers"][0]["key"], key)
            self.assertEqual(result["sources"], ["本地文献库"])

    def test_supplement_failure_keeps_real_results_and_reports_partial_coverage(self):
        parent = Path(__file__).resolve().parent.parent / ".test-tmp"
        parent.mkdir(exist_ok=True)
        with tempfile.TemporaryDirectory(dir=parent) as temp:
            root = Path(temp)
            profile = copy.deepcopy(PROFILE)
            profile["sources"].append("openalex")
            profile["credentials"] = {"openalex": {"file": ".credentials/fixture.dpapi"}}
            digest.write_json(root / "profile.json", profile)
            def unavailable(*_):
                raise RuntimeError("Protected key unavailable")
            result = workspace_search(root, "Some title", lambda query: {"query": query, "mode": "title", "sources": ["Crossref"], "papers": [paper()]}, unavailable)
            self.assertEqual(len(result["papers"]), 1)
            self.assertTrue(result["warnings"])


if __name__ == "__main__":
    unittest.main()
