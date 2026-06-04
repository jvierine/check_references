import unittest

from check_references.make_bibtex import add_merged_candidates, looks_like_ads_bibcode, looks_like_doi, render_bibtex


class MakeBibtexTests(unittest.TestCase):
    def test_detects_doi(self):
        self.assertTrue(looks_like_doi("10.1029/JZ067i010p03851"))
        self.assertTrue(looks_like_doi("https://doi.org/10.1029/JZ067i010p03851"))
        self.assertFalse(looks_like_doi("Radio Echoes from a Manned Satellite during Re-Entry"))

    def test_detects_ads_bibcode(self):
        self.assertTrue(looks_like_ads_bibcode("1962JGR....67.3851L"))
        self.assertFalse(looks_like_ads_bibcode("10.1029/JZ067i010p03851"))

    def test_render_bibtex(self):
        bibtex = render_bibtex("article", "lin_1962_radio", {"title": "Radio Echoes", "year": "1962"})
        self.assertIn("@article{lin_1962_radio,", bibtex)
        self.assertIn("title", bibtex)

    def test_adds_merged_candidate_for_matching_doi(self):
        candidates = [
            {
                "source": "crossref",
                "entry_type": "article",
                "doi": "10.1234/example",
                "fields": {"title": "Example title", "doi": "10.1234/example", "year": "2026"},
                "raw": {},
            },
            {
                "source": "ads",
                "entry_type": "article",
                "doi": "10.1234/example",
                "bibcode": "2026Test....1....A",
                "fields": {"title": "Example Title", "adsurl": "https://ui.adsabs.harvard.edu/abs/2026Test....1....A"},
                "raw": {},
            },
        ]
        merged = add_merged_candidates(candidates)
        self.assertEqual(merged[0]["source"], "merged")
        self.assertIn("adsurl", merged[0]["fields"])


if __name__ == "__main__":
    unittest.main()
