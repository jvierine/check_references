# Check References

Did you or your student use AI to create a bibtex file with citations. Use this tool to cross-check with NASA ADS and cross-ref.org to see what is real and what is AI slop. Also, complete your bibtex entries in the process.

`check_references` checks a BibTeX file against Crossref, NASA ADS, and cited web pages. It writes both a human-readable HTML report and a machine-readable JSON report so Codex or another tool can act on the results.

The checker compares, when available:

- title
- first author
- year
- journal/container title
- volume
- pages
- DOI

It also adds clickable links for DOI, NASA ADS, arXiv, Crossref, and cited URLs.

BibLaTeX entry types, including `@online` and `@software`, are preserved rather
than silently skipped. Web references are checked against their cited URLs.

## Install

```sh
python -m pip install -e .
```

## NASA ADS API Key

The tool reads the ADS key from a local untracked file named `.ads_api_key` in the current working directory:

```sh
printf '%s\n' 'YOUR_ADS_API_KEY' > .ads_api_key
```

Alternatively, set `NASA_ADS_API_KEY` in the environment.

## Run

```sh
check-references references.bib --out-dir reference_report
```

This writes:

- `reference_report/report.html`
- `reference_report/report.json`
- `reference_report/cache.json`

The HTML page has clickable citation links and local manual validation buttons. The manual button state is stored in browser `localStorage`; the authoritative automated output is `report.json`.

For explicit subcommands, the same check is:

```sh
check-references check references.bib --out-dir reference_report
```

## Create BibTeX

Create a BibTeX entry from a DOI, ADS bibcode, or title query:

```sh
check-references make-bibtex '10.1029/JZ067i010p03851'
check-references make-bibtex '1962JGR....67.3851L'
check-references make-bibtex 'Radio Echoes from a Manned Satellite during Re-Entry' --list
```

Write the selected entry and candidate metadata:

```sh
check-references make-bibtex 'Radio Echoes from a Manned Satellite during Re-Entry' \
  --list \
  --index 0 \
  --output lin_1962_mercury_reentry.bib \
  --json-out lin_1962_mercury_reentry.json
```

The candidate JSON includes Crossref and NASA ADS candidates, source metadata, ranking scores, and the generated BibTeX for each candidate.

When Crossref and NASA ADS return records with the same DOI, the tool adds a `merged` candidate before the individual source candidates. The merged entry uses Crossref bibliographic fields where available and adds ADS-specific metadata such as `adsurl`.

## Test

```sh
python -m unittest discover -s tests
```

## JSON Output

Each entry in `report.json` includes:

- `status`: `ok` or `check`
- `bibtex`: parsed BibTeX fields
- `links`: DOI/ADS/arXiv/Crossref/cited URL links
- `sources`: raw Crossref, ADS, and web results
- `checks`: per-field comparison results

This makes it suitable for Codex-driven follow-up edits to a BibTeX file.
