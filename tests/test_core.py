import unittest
from pathlib import Path
from tempfile import TemporaryDirectory

from check_references.core import (
    arxiv_id_from_text,
    author_match,
    load_bibtex,
    normalize_doi,
    normalize_pages,
    pages_match,
    should_query_scholarly,
    title_match,
    token_overlap,
)


class CoreTests(unittest.TestCase):
    def test_load_biblatex_preserves_online_and_custom_entries(self):
        source = """@online{mission,
 title={Mission status}, url={https://example.org/mission}, year={2026}
}
@software{tool,
 title={Analysis tool}, url={https://example.org/tool}, year={2026}
}
@article{paper,
 title={Research paper}, author={Smith, A.}, year={2025}
}
"""
        with TemporaryDirectory() as directory:
            path = Path(directory) / "references.bib"
            path.write_text(source, encoding="utf-8")
            entries, raw = load_bibtex(path)
        self.assertEqual({entry["ID"] for entry in entries}, {"mission", "tool", "paper"})
        self.assertEqual(set(raw), {"mission", "tool", "paper"})
        mission = next(entry for entry in entries if entry["ID"] == "mission")
        self.assertEqual(mission["ENTRYTYPE"], "online")
        self.assertFalse(should_query_scholarly(mission))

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
