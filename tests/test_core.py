import unittest

from check_references.core import (
    arxiv_id_from_text,
    author_match,
    normalize_doi,
    normalize_pages,
    pages_match,
    should_query_scholarly,
    title_match,
    token_overlap,
)


class CoreTests(unittest.TestCase):
    def test_normalize_doi(self):
        self.assertEqual(normalize_doi("https://doi.org/10.1029/JZ067i010p03851"), "10.1029/jz067i010p03851")

    def test_title_match_strips_ads_xmltex(self):
        ads_title = "Four-dimensional mesospheric winds using Gaussian process regression on multistatic specular&lt;?xmltex \\hack{ }?&gt; meteor radar observations"
        bib_title = "Four-dimensional mesospheric winds using Gaussian process regression on multistatic specular meteor radar observations"
        self.assertTrue(title_match(ads_title, bib_title))

    def test_token_overlap(self):
        self.assertGreaterEqual(token_overlap("Meteor Science and Engineering", "Meteor science engineering"), 0.9)

    def test_pages(self):
        self.assertEqual(normalize_pages("10088--10098"), normalize_pages("10088-10098"))
        self.assertTrue(pages_match("261--285", "261"))

    def test_author_match(self):
        self.assertTrue(author_match(["Southworth", "Hawkins"], ["Southworth, R. B.", "Hawkins, G. S."]))

    def test_arxiv_id_from_eprint(self):
        self.assertEqual(arxiv_id_from_text("2401.12345"), "2401.12345")

    def test_misc_url_is_web_reference(self):
        entry = {"ENTRYTYPE": "misc", "url": "https://doi.org/10.5281/zenodo.20507006", "doi": "10.5281/zenodo.20507006"}
        self.assertFalse(should_query_scholarly(entry))


if __name__ == "__main__":
    unittest.main()
