from __future__ import annotations

import html
import json
import re
from dataclasses import dataclass
from pathlib import Path
from typing import Any
from urllib.parse import urlparse

import bibtexparser
from bibtexparser.bparser import BibTexParser
import requests
from bs4 import BeautifulSoup
from habanero import Crossref


ADS_API = "https://api.adsabs.harvard.edu/v1/search/query"
USER_AGENT = "check-references/0.1"
SCHOLARLY_TYPES = {"article", "book", "inbook", "incollection", "inproceedings", "proceedings", "phdthesis", "mastersthesis"}


@dataclass
class Options:
    ads_api_key: str | None = None
    timeout_s: int = 20
    crossref_rows: int = 5
    ads_rows: int = 5
    check_web: bool = True


def load_bibtex(path: Path) -> tuple[list[dict[str, Any]], dict[str, str]]:
    text = path.read_text(encoding="utf-8")
    # BibLaTeX uses entry types such as @online that the default parser drops.
    db = bibtexparser.loads(text, parser=BibTexParser(ignore_nonstandard_types=False))
    raw: dict[str, str] = {}
    for match in re.finditer(r"(?ms)^@\w+\s*\{\s*([^,\s]+)\s*,.*?(?=^@\w+\s*\{|\Z)", text):
        raw[match.group(1)] = match.group(0).strip()
    return db.entries, raw


def normalize_text(text: str | None) -> str:
    text = html.unescape(text or "")
    text = re.sub(r"<\?xmltex.*?\?>", " ", text)
    text = re.sub(r"<[^>]+>", " ", text)
    text = re.sub(r"[{}]", "", text)
    text = text.replace("--", "-")
    text = re.sub(r"[^a-z0-9]+", " ", text.lower())
    return " ".join(text.split())


def normalize_doi(doi: str | None) -> str:
    doi = (doi or "").strip()
    doi = re.sub(r"^https?://(dx\.)?doi\.org/", "", doi, flags=re.I)
    return doi.lower()


def normalize_pages(pages: str | None) -> str:
    pages = pages or ""
    pages = pages.replace("--", "-")
    pages = re.sub(r"\s+", "", pages)
    return pages.lower()


def pages_match(bib_pages: str | None, source_pages: str | None) -> bool:
    bib = normalize_pages(bib_pages)
    source = normalize_pages(source_pages)
    if not bib or not source:
        return False
    if bib == source:
        return True
    return bib.split("-")[0] == source.split("-")[0]


def title_match(a: str | None, b: str | None) -> bool:
    aa = normalize_text(a)
    bb = normalize_text(b)
    return bool(aa and bb and (aa == bb or aa in bb or bb in aa))


def token_overlap(a: str | None, b: str | None) -> float:
    stop = {"a", "an", "and", "as", "by", "for", "from", "in", "of", "on", "or", "the", "to", "with"}
    aa = {tok for tok in normalize_text(a).split() if len(tok) > 2 and tok not in stop}
    bb = {tok for tok in normalize_text(b).split() if len(tok) > 2 and tok not in stop}
    if not aa or not bb:
        return 0.0
    return len(aa & bb) / min(len(aa), len(bb))


def split_authors(author_field: str | None) -> list[str]:
    if not author_field:
        return []
    authors = []
    for author in re.split(r"\s+and\s+", author_field):
        clean = normalize_text(author)
        if clean:
            parts = clean.split()
            authors.append(parts[0] if "," in author else parts[-1])
    return authors


def author_match(bib_authors: list[str], source_authors: list[str]) -> bool | None:
    if not bib_authors or not source_authors:
        return None
    bib_last = normalize_text(bib_authors[0])
    src_last = normalize_text(source_authors[0])
    return bool(bib_last and src_last and (bib_last == src_last or bib_last in src_last or src_last in bib_last))


def year_from_crossref(item: dict[str, Any]) -> str:
    for field in ("published-print", "published-online", "issued", "published"):
        parts = item.get(field, {}).get("date-parts", [])
        if parts and parts[0] and parts[0][0]:
            return str(parts[0][0])
    return ""


def crossref_authors(item: dict[str, Any]) -> list[str]:
    authors = []
    for row in item.get("author", []) or []:
        family = row.get("family")
        if family:
            authors.append(family)
    return authors


def ads_bibcode(entry: dict[str, Any]) -> str:
    match = re.search(r"/abs/([^/?#]+)", entry.get("adsurl", ""))
    return match.group(1) if match else ""


def ads_year(doc: dict[str, Any]) -> str:
    if doc.get("year"):
        return str(doc["year"])
    return str(doc.get("pubdate", ""))[:4]


def doi_url(doi: str | None) -> str:
    doi = normalize_doi(doi)
    return f"https://doi.org/{doi}" if doi else ""


def arxiv_id_from_text(text: str | None) -> str:
    text = text or ""
    if re.fullmatch(r"[0-9]{4}\.[0-9]{4,5}(?:v[0-9]+)?", text.strip()):
        return text.strip()
    patterns = [
        r"arxiv[:/ ]+([0-9]{4}\.[0-9]{4,5}(?:v[0-9]+)?)",
        r"arxiv[:/ ]+([a-z-]+(?:\.[A-Z]{2})?/[0-9]{7}(?:v[0-9]+)?)",
    ]
    for pattern in patterns:
        match = re.search(pattern, text, flags=re.I)
        if match:
            return match.group(1)
    return ""


def arxiv_url(arxiv_id: str | None) -> str:
    return f"https://arxiv.org/abs/{arxiv_id}" if arxiv_id else ""


def cache_get(cache: dict[str, Any], namespace: str, key: str) -> Any | None:
    return cache.get(namespace, {}).get(key)


def cache_put(cache: dict[str, Any], namespace: str, key: str, value: Any) -> None:
    cache.setdefault(namespace, {})[key] = value


def crossref_lookup(entry: dict[str, Any], options: Options, cache: dict[str, Any], cr: Crossref) -> dict[str, Any]:
    doi = normalize_doi(entry.get("doi"))
    title = entry.get("title", "")
    cache_key = doi or normalize_text(title)
    cached = cache_get(cache, "crossref", cache_key)
    if cached is not None:
        return cached

    result: dict[str, Any] = {"checked": True, "found": False, "error": None}
    try:
        if doi:
            item = cr.works(ids=doi).get("message", {})
        else:
            items = cr.works(query_title=title, limit=options.crossref_rows).get("message", {}).get("items", [])
            item = max(items, key=lambda row: token_overlap(" ".join(row.get("title", []) or []), title)) if items else {}
        if item:
            result = {
                "checked": True,
                "found": True,
                "title": " ".join(item.get("title", []) or []),
                "year": year_from_crossref(item),
                "journal": " ".join(item.get("container-title", []) or []),
                "volume": str(item.get("volume", "")),
                "pages": str(item.get("page", "")),
                "doi": item.get("DOI", ""),
                "authors": crossref_authors(item),
                "type": item.get("type", ""),
                "url": item.get("URL", "") or doi_url(item.get("DOI")),
                "score": item.get("score"),
            }
    except Exception as exc:
        result = {"checked": True, "found": False, "error": str(exc)}
    cache_put(cache, "crossref", cache_key, result)
    return result


def ads_lookup(entry: dict[str, Any], options: Options, cache: dict[str, Any]) -> dict[str, Any]:
    if not options.ads_api_key:
        return {"checked": False, "found": False, "error": "ADS API key not configured"}

    doi = normalize_doi(entry.get("doi"))
    bibcode = ads_bibcode(entry)
    title = entry.get("title", "")
    cache_key = doi or bibcode or normalize_text(title)
    cached = cache_get(cache, "ads", cache_key)
    if cached is not None:
        return cached

    queries = []
    if doi:
        queries.append(f'doi:"{doi}"')
    if bibcode:
        queries.append(f'bibcode:"{bibcode}"')
    if title:
        queries.append(f'title:"{title}"')

    result: dict[str, Any] = {"checked": True, "found": False, "error": None}
    fields = "title,year,pubdate,bibcode,doi,pub,author,volume,page,identifier,links_data"
    headers = {"Authorization": f"Bearer {options.ads_api_key}", "User-Agent": USER_AGENT}
    try:
        for query in queries:
            response = requests.get(
                ADS_API,
                params={"q": query, "fl": fields, "rows": options.ads_rows},
                headers=headers,
                timeout=options.timeout_s,
            )
            response.raise_for_status()
            docs = response.json().get("response", {}).get("docs", [])
            if not docs:
                continue
            doc = max(docs, key=lambda row: token_overlap(" ".join(row.get("title", []) or []), title))
            identifiers = doc.get("identifier", []) or []
            arxiv_id = next((arxiv_id_from_text(identifier) for identifier in identifiers if arxiv_id_from_text(identifier)), "")
            result = {
                "checked": True,
                "found": True,
                "title": " ".join(doc.get("title", []) or []),
                "year": ads_year(doc),
                "journal": doc.get("pub", ""),
                "volume": str(doc.get("volume", "")),
                "pages": str(doc.get("page", [None])[0] if isinstance(doc.get("page"), list) and doc.get("page") else doc.get("page", "")),
                "doi": "; ".join(doc.get("doi", []) or []),
                "authors": doc.get("author", []) or [],
                "bibcode": doc.get("bibcode", ""),
                "url": f"https://ui.adsabs.harvard.edu/abs/{doc.get('bibcode', '')}" if doc.get("bibcode") else "",
                "arxiv": arxiv_id,
                "arxiv_url": arxiv_url(arxiv_id),
                "query": query,
                "error": None,
            }
            break
    except Exception as exc:
        result = {"checked": True, "found": False, "error": str(exc)}
    cache_put(cache, "ads", cache_key, result)
    return result


def web_lookup(entry: dict[str, Any], options: Options, cache: dict[str, Any]) -> dict[str, Any]:
    url = entry.get("url") or doi_url(entry.get("doi")) or arxiv_url(arxiv_id_from_text(entry.get("eprint") or ""))
    if not url or not options.check_web:
        return {"checked": False, "found": False}

    cached = cache_get(cache, "web", url)
    if cached is not None:
        return cached

    result: dict[str, Any] = {"checked": True, "found": False, "ok": False, "url": url, "error": None}
    try:
        response = requests.get(url, timeout=options.timeout_s, allow_redirects=True, headers={"User-Agent": USER_AGENT})
        body = response.text[:300000]
        soup = BeautifulSoup(body, "html.parser")
        page_title = soup.title.get_text(" ", strip=True) if soup.title else ""
        text = soup.get_text(" ", strip=True)[:20000]
        title_overlap = token_overlap(page_title, entry.get("title", ""))
        text_overlap = token_overlap(text, entry.get("title", ""))
        same_site = urlparse(response.url).netloc.lower() == urlparse(url).netloc.lower()
        doi_ok = bool(normalize_doi(entry.get("doi")) and normalize_doi(entry.get("doi")) in normalize_doi(body))
        ok = bool(response.ok and (title_overlap >= 0.5 or text_overlap >= 0.5 or same_site or doi_ok))
        result = {
            "checked": True,
            "found": response.ok,
            "ok": ok,
            "status": response.status_code,
            "url": url,
            "final_url": response.url,
            "page_title": page_title,
            "title_overlap": round(title_overlap, 3),
            "text_overlap": round(text_overlap, 3),
            "same_site": same_site,
            "doi_match": doi_ok,
            "error": None,
        }
    except Exception as exc:
        result = {"checked": True, "found": False, "ok": False, "url": url, "error": str(exc)}
    cache_put(cache, "web", url, result)
    return result


def bib_authors(entry: dict[str, Any]) -> list[str]:
    return split_authors(entry.get("author"))


def check_source(entry: dict[str, Any], source_name: str, source: dict[str, Any]) -> dict[str, Any]:
    checks = []
    if not source.get("checked", True):
        return {"source": source_name, "checked": False, "valid": False, "checks": checks}
    if not source.get("found"):
        checks.append({"field": "found", "ok": False, "bib": True, "source": False})
        return {"source": source_name, "checked": True, "valid": False, "checks": checks}

    def add(field: str, ok: bool | None, bib: Any, found: Any) -> None:
        if ok is not None:
            checks.append({"field": field, "ok": bool(ok), "bib": bib, "source": found})

    add("title", title_match(entry.get("title"), source.get("title")), entry.get("title", ""), source.get("title", ""))
    if entry.get("year") and source.get("year"):
        add("year", str(entry.get("year"))[:4] == str(source.get("year"))[:4], entry.get("year", ""), source.get("year", ""))
    if entry.get("doi") and source.get("doi"):
        source_dois = [normalize_doi(part) for part in str(source.get("doi", "")).split(";")]
        add("doi", normalize_doi(entry.get("doi")) in source_dois, entry.get("doi", ""), source.get("doi", ""))
    if entry.get("journal") and source.get("journal"):
        add("journal", title_match(entry.get("journal"), source.get("journal")), entry.get("journal", ""), source.get("journal", ""))
    if entry.get("volume") and source.get("volume"):
        add("volume", normalize_text(entry.get("volume")) == normalize_text(source.get("volume")), entry.get("volume", ""), source.get("volume", ""))
    if entry.get("pages") and source.get("pages"):
        add("pages", pages_match(entry.get("pages"), source.get("pages")), entry.get("pages", ""), source.get("pages", ""))
    add("first_author", author_match(bib_authors(entry), source.get("authors", [])), bib_authors(entry), source.get("authors", []))

    valid = bool(checks) and all(row["ok"] for row in checks)
    return {"source": source_name, "checked": True, "valid": valid, "checks": checks}


def primary_links(entry: dict[str, Any], crossref: dict[str, Any], ads: dict[str, Any], web: dict[str, Any]) -> list[dict[str, str]]:
    links = []
    doi = entry.get("doi") or crossref.get("doi") or ads.get("doi", "").split(";")[0]
    if doi_url(doi):
        links.append({"label": "DOI", "url": doi_url(doi)})
    arxiv_id = arxiv_id_from_text(entry.get("eprint") or entry.get("url", "")) or ads.get("arxiv", "")
    if arxiv_url(arxiv_id):
        links.append({"label": "arXiv", "url": arxiv_url(arxiv_id)})
    if ads.get("url"):
        links.append({"label": "ADS", "url": ads["url"]})
    if crossref.get("url"):
        links.append({"label": "Crossref", "url": crossref["url"]})
    if entry.get("url"):
        links.append({"label": "Cited URL", "url": entry["url"]})
    if web.get("final_url") and web.get("final_url") != entry.get("url"):
        links.append({"label": "Final URL", "url": web["final_url"]})

    seen = set()
    unique = []
    for link in links:
        if link["url"] and link["url"] not in seen:
            seen.add(link["url"])
            unique.append(link)
    return unique


def should_query_scholarly(entry: dict[str, Any]) -> bool:
    if entry.get("ENTRYTYPE", "").lower() in {"misc", "online"} and entry.get("url"):
        return False
    if normalize_doi(entry.get("doi")) or ads_bibcode(entry):
        return True
    if entry.get("ENTRYTYPE", "").lower() in SCHOLARLY_TYPES:
        return True
    return False


def check_entry(entry: dict[str, Any], raw: str, options: Options, cache: dict[str, Any], cr: Crossref) -> dict[str, Any]:
    scholarly = should_query_scholarly(entry)
    crossref = crossref_lookup(entry, options, cache, cr) if scholarly else {"checked": False, "found": False}
    ads = ads_lookup(entry, options, cache) if scholarly else {"checked": False, "found": False}
    web = web_lookup(entry, options, cache) if entry.get("url") and not scholarly else {"checked": False, "found": False}
    crossref_check = check_source(entry, "crossref", crossref)
    ads_check = check_source(entry, "ads", ads)
    source_valid = crossref_check["valid"] or ads_check["valid"]
    web_valid = bool(web.get("checked") and web.get("ok"))
    if scholarly:
        overall = source_valid
    elif web.get("checked"):
        overall = web_valid
    else:
        overall = False
    status = "ok" if overall else "check"
    return {
        "key": entry.get("ID", ""),
        "entry_type": entry.get("ENTRYTYPE", ""),
        "status": status,
        "bibtex": entry,
        "raw_bibtex": raw,
        "links": primary_links(entry, crossref, ads, web),
        "sources": {"crossref": crossref, "ads": ads, "web": web},
        "checks": {"crossref": crossref_check, "ads": ads_check, "web": {"checked": web.get("checked", False), "valid": web_valid}},
    }


def check_bibtex(path: Path, options: Options, cache_path: Path | None = None) -> dict[str, Any]:
    entries, raw = load_bibtex(path)
    cache = json.loads(cache_path.read_text(encoding="utf-8")) if cache_path and cache_path.exists() else {}
    cr = Crossref()
    results = []
    for idx, entry in enumerate(entries, start=1):
        key = entry.get("ID", f"entry-{idx}")
        print(f"[{idx}/{len(entries)}] {key}", flush=True)
        result = check_entry(entry, raw.get(key, ""), options, cache, cr)
        results.append(result)
        if cache_path:
            cache_path.write_text(json.dumps(cache, indent=2, sort_keys=True), encoding="utf-8")
    summary = {
        "total": len(results),
        "ok": sum(1 for row in results if row["status"] == "ok"),
        "check": sum(1 for row in results if row["status"] != "ok"),
    }
    return {"bibtex_file": str(path), "summary": summary, "entries": results}
