import unittest

from check_references.render import render_value


class RenderTests(unittest.TestCase):
    def test_doi_value_is_link(self):
        html = render_value("doi", "10.1029/JZ067i010p03851")
        self.assertIn("href='https://doi.org/10.1029/JZ067i010p03851'", html)

    def test_bibcode_value_is_ads_link(self):
        html = render_value("bibcode", "1962JGR....67.3851L")
        self.assertIn("href='https://ui.adsabs.harvard.edu/abs/1962JGR....67.3851L'", html)

    def test_arxiv_value_is_link(self):
        html = render_value("arxiv", "2401.12345")
        self.assertIn("href='https://arxiv.org/abs/2401.12345'", html)


if __name__ == "__main__":
    unittest.main()
