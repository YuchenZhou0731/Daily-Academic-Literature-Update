"""Isolated checks for user stars, keyword provenance and bounded ranking."""
import copy
import datetime as dt
import json
from pathlib import Path
import sys
import tempfile
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parent))
import digest
import favorites
from test_digest import PROFILE, TODAY, paper


class FavoriteTests(unittest.TestCase):
    def setUp(self):
        parent = Path(__file__).resolve().parent.parent / ".test-tmp"
        parent.mkdir(exist_ok=True)
        self.temp = tempfile.TemporaryDirectory(dir=parent)
        self.root = Path(self.temp.name)
        self.profile = copy.deepcopy(PROFILE)
        self.profile["learning"] = {"enabled": True, "max_keywords": 16, "max_score_boost": 6, "background_limit": 100}
        digest.write_json(self.root / "profile.json", self.profile)
        self.store = digest.Store(self.root)

    def tearDown(self):
        self.store.close()
        self.temp.cleanup()

    def put(self, *items):
        with self.store.db:
            return [self.store.upsert(item) for item in items]

    def test_star_persists_by_doi_and_repeated_click_is_idempotent(self):
        key, = self.put(paper())
        before = (self.root / "profile.json").read_bytes()
        first = favorites.set_favorite(self.store, self.profile, "HTTPS://DOI.ORG/10.1234/PAPER.1", True)
        second = favorites.set_favorite(self.store, self.profile, key, True)
        self.assertEqual(first["learning"]["signature"], second["learning"]["signature"])
        self.store.close()
        self.store = digest.Store(self.root)
        self.assertEqual([item["key"] for item in favorites.active_favorites(self.store)], [key])
        self.assertEqual((self.root / "profile.json").read_bytes(), before)

    def test_unknown_identifier_and_nonboolean_state_do_not_write(self):
        with self.assertRaises(ValueError):
            favorites.set_favorite(self.store, self.profile, "missing", True)
        key, = self.put(paper())
        with self.assertRaises(ValueError):
            favorites.set_favorite(self.store, self.profile, key, "true")
        self.assertEqual(favorites.active_favorites(self.store), [])

    def test_unstar_recomputes_from_remaining_favorites(self):
        first, second = self.put(paper(1, title="Theta occlusion in delta alpha beta"), paper(2, title="Epsilon iota and zeta scattering"))
        favorites.set_favorite(self.store, self.profile, first, True)
        favorites.set_favorite(self.store, self.profile, second, True)
        result = favorites.set_favorite(self.store, self.profile, first, False)
        self.assertEqual(result["learning"]["favorite_count"], 1)
        self.assertTrue(all(evidence["key"] == second for term in result["learning"]["terms"] for evidence in term["papers"]))
        result = favorites.set_favorite(self.store, self.profile, second, False)
        self.assertEqual(result["learning"]["terms"], [])
        self.assertEqual(result["learning"]["favorite_count"], 0)

    def test_keyword_evidence_comes_from_metadata_not_analysis_or_authors(self):
        key, = self.put(paper(title="Epsilon lambda transport", abstract="", authors=["InventedAuthorPhrase"], analysis={"method": "InventedAnalysisPhrase"}))
        model = favorites.set_favorite(self.store, self.profile, key, True)["learning"]
        self.assertTrue(model["terms"])
        encoded = json.dumps(model).lower()
        self.assertNotIn("inventedauthorphrase", encoded)
        self.assertNotIn("inventedanalysisphrase", encoded)
        self.assertTrue(all(item["fields"] == ["title"] for term in model["terms"] for item in term["papers"]))

    def test_more_favorites_increase_document_support_without_double_counting(self):
        first, second = self.put(paper(1, title="Epsilon theta occlusion", abstract="Theta occlusion in alpha beta."),
                                 paper(2, title="Delta and epsilon theta occlusion", abstract="Theta occlusion in zeta kappa."))
        favorites.set_favorite(self.store, self.profile, first, True)
        model = favorites.set_favorite(self.store, self.profile, second, True)["learning"]
        common = [term for term in model["terms"] if "theta" in term["normalized"] and term["support"] == 2]
        self.assertTrue(common)
        self.assertTrue(all(len({item["key"] for item in term["papers"]}) == term["support"] for term in model["terms"]))

    def test_learned_keywords_boost_only_eligible_candidates_and_respect_cap(self):
        keys = self.put(
            paper(1, title="Theta occlusion for delta zeta alpha beta", abstract="Theta occlusion resolves epsilon gaps. Theta occlusion controls zeta kappa."),
            paper(2, abstract="Delta alpha beta and epsilon structure. Theta occlusion controls kappa."),
            paper(3, abstract="Delta alpha beta and epsilon structure. Numerical integration is discussed."),
            paper(4, title="Theta occlusion in a video game", abstract="Interactive computer graphics."),
            paper(5, published=(TODAY + dt.timedelta(days=365)).isoformat()))
        favorites.set_favorite(self.store, self.profile, keys[0], True)
        candidates = {item["key"]: item for item in self.store.candidates(self.profile)}
        self.assertNotIn(keys[3], candidates)
        self.assertNotIn(keys[4], candidates)
        self.assertEqual(candidates[keys[1]]["base_score"], candidates[keys[2]]["base_score"])
        self.assertGreater(candidates[keys[1]]["preference_boost"], candidates[keys[2]]["preference_boost"])
        self.assertTrue(all(0 <= item["preference_boost"] <= 6 for item in candidates.values()))
        favorites.set_favorite(self.store, self.profile, keys[0], False)
        self.assertTrue(all(item["preference_boost"] == 0 for item in self.store.candidates(self.profile)))

    def test_ignore_and_restore_keyword_preserve_stars_and_explicit_profile(self):
        key, = self.put(paper())
        model = favorites.set_favorite(self.store, self.profile, key, True)["learning"]
        word = model["terms"][0]["term"]
        explicit = copy.deepcopy(self.profile)
        ignored = favorites.ignore_term(self.store, self.profile, word)
        self.assertNotIn(digest.normalized(word), [term["normalized"] for term in ignored["terms"]])
        self.assertEqual(ignored["favorite_count"], 1)
        restored = favorites.ignore_term(self.store, self.profile, word, False)
        self.assertIn(digest.normalized(word), [term["normalized"] for term in restored["terms"]])
        self.assertEqual(self.profile, explicit)

    def test_metadata_enrichment_refreshes_learning_without_another_star(self):
        key, = self.put(paper(abstract=""))
        first = favorites.set_favorite(self.store, self.profile, key, True)["learning"]
        self.put(paper(abstract="Theta occlusion determines epsilon lambda transport. Theta occlusion is quantified."))
        updated = favorites.learned_model(self.store, self.profile)
        self.assertNotEqual(first["signature"], updated["signature"])
        self.assertTrue(any("abstract" in evidence["fields"] for term in updated["terms"] for evidence in term["papers"]))

    def test_old_favorite_remains_in_library_without_becoming_a_new_candidate(self):
        key, = self.put(paper(published=(TODAY - dt.timedelta(days=500)).isoformat()))
        favorites.set_favorite(self.store, self.profile, key, True)
        self.assertEqual(self.store.candidates(self.profile), [])
        data = digest.library_data(self.store, self.profile)
        self.assertEqual([item["key"] for item in data["papers"]], [key])
        self.assertTrue(data["papers"][0]["starred"])

    def test_disabling_learning_keeps_favorites(self):
        key, = self.put(paper())
        favorites.set_favorite(self.store, self.profile, key, True)
        self.profile["learning"]["enabled"] = False
        model = favorites.learned_model(self.store, self.profile)
        self.assertEqual(model["favorite_count"], 1)
        self.assertEqual(model["terms"], [])
        self.assertTrue(all(item["preference_boost"] == 0 for item in self.store.candidates(self.profile)))

    def test_no_favorites_means_no_automatic_training(self):
        self.put(paper())
        data = digest.library_data(self.store, self.profile)
        self.assertEqual(data["learning"]["favorite_count"], 0)
        self.assertEqual(data["learning"]["terms"], [])



if __name__ == "__main__":
    unittest.main()
