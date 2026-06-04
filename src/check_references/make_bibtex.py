from __future__ import annotations

import json
import re
from typing import Any

import requests
from habanero import Crossref

from .core import ADS_API, Options, USER_AGENT, ads_year, arxiv_id_from_text, arxiv_url, doi_url, normalize_doi, normalize_text, token_overlap, year_from_crossref


def looks_like_doi(text: str) -> bool:
    return bool(re.match(r"^(https?://(dx\.)?doi\.org/)?10\.\S+/\S+$", text.strip(), flags=re.I))


def looks_like_ads_bibcode(text: str) -> bool:
    return bool(re.match(r"^\d{4}.{14}[A-Za-z.]$", text.strip()))


def latex_protect(text: str | None) -> str:
    text = text or ""
    text = text.replace("{", "").replace("}", "")
    for word in re.findall(r"\b[A-Z][A-Z0-9-]{1,}\b", text):
        text = re.sub(rf"\b{re.escape(word)}\b", "{" + word + "}", text)
    return text


def make_key(authors: list[str], year: str, title: str) -> str:
    first = "ref"
    if authors:
        author = authors[0]
        first = normalize_text(author.split(",")[0]).split()[0] if normalize_text(author) else "ref"
    word = next((tok for tok in normalize_text(title).split() if len(tok) > 3), "work")
    return f"{first}_{year or 'noyear'}_{word}"


def crossref_type_to_bibtex(work_type: str) -> str:
    return {
        "journal-article": "article",
        "proceedings-article": "inproceedings",
        "book": "book",
        "book-chapter": "incollection",
        "posted-content": "misc",
        "report": "techreport",
    }.get(work_type, "misc")


def crossref_authors(item: dict[str, Any]) -> list[str]:
    authors = []
    for row in item.get("author", []) or []:
        family = row.get("family", "")
        given = row.get("given", "")
        if family and given:
            authors.append(f"{family}, {given}")
        elif family:
            authors.append(family)
    return authors


def ads_authors(doc: dict[str, Any]) -> list[str]:
    return list(doc.get("author", []) or [])


def field_lines(fields: dict[str, Any]) -> list[str]:
    order = [
        "author",
        "title",
        "journal",
        "booktitle",
        "publisher",
        "volume",
        "number",
        "pages",
        "year",
        "doi",
        "eprint",
        "archivePrefix",
        "primaryClass",
        "url",
        "adsurl",
    ]
    lines = []
    for key in order:
        value = fields.get(key)
        if value not in (None, "", []):
            lines.append(f"  {key:<13}= {{{value}}},")
    return lines


def render_bibtex(entry_type: str, key: str, fields: dict[str, Any]) -> str:
    return "\n".join([f"@{entry_type}{{{key},", *field_lines(fields), "}"])


def candidate_from_crossref(item: dict[str, Any]) -> dict[str, Any]:
    title = " ".join(item.get("title", []) or [])
    authors = crossref_authors(item)
    year = year_from_crossref(item)
    entry_type = crossref_type_to_bibtex(item.get("type", ""))
    container = " ".join(item.get("container-title", []) or [])
    fields: dict[str, Any] = {
        "author": " and ".join(authors),
        "title": latex_protect(title),
        "year": year,
        "doi": item.get("DOI", ""),
        "url": item.get("URL", "") or doi_url(item.get("DOI")),
        "volume": item.get("volume", ""),
        "number": item.get("issue", ""),
        "pages": str(item.get("page", "")).replace("-", "--"),
        "publisher": item.get("publisher", "") if entry_type == "book" else "",
    }
    if entry_type == "article":
        fields["journal"] = latex_protect(container)
    elif container:
        fields["booktitle"] = latex_protect(container)
    key = make_key(authors, year, title)
    return {
        "source": "crossref",
        "score": item.get("score"),
        "entry_type": entry_type,
        "key": key,
        "title": title,
        "year": year,
        "doi": item.get("DOI", ""),
        "url": item.get("URL", "") or doi_url(item.get("DOI")),
        "fields": fields,
        "bibtex": render_bibtex(entry_type, key, fields),
        "raw": item,
    }


def candidate_from_ads(doc: dict[str, Any]) -> dict[str, Any]:
    title = " ".join(doc.get("title", []) or [])
    authors = ads_authors(doc)
    year = ads_year(doc)
    doi = "; ".join(doc.get("doi", []) or [])
    identifiers = doc.get("identifier", []) or []
    arxiv_id = next((arxiv_id_from_text(identifier) for identifier in identifiers if arxiv_id_from_text(identifier)), "")
    pub = doc.get("pub", "")
    fields: dict[str, Any] = {
        "author": " and ".join(authors),
        "title": latex_protect(title),
        "journal": latex_protect(pub),
        "volume": doc.get("volume", ""),
        "pages": str(doc.get("page", [None])[0] if isinstance(doc.get("page"), list) and doc.get("page") else doc.get("page", "")).replace("-", "--"),
        "year": year,
        "doi": doi.split(";")[0].strip(),
        "eprint": arxiv_id,
        "archivePrefix": "arXiv" if arxiv_id else "",
        "url": arxiv_url(arxiv_id) if arxiv_id and not doi else doi_url(doi.split(";")[0].strip()),
        "adsurl": f"https://ui.adsabs.harvard.edu/abs/{doc.get('bibcode', '')}" if doc.get("bibcode") else "",
    }
    key = make_key(authors, year, title)
    return {
        "source": "ads",
        "score": doc.get("score"),
        "entry_type": "article" if pub else "misc",
        "key": key,
        "title": title,
        "year": year,
        "doi": doi,
        "bibcode": doc.get("bibcode", ""),
        "url": fields.get("url") or fields.get("adsurl"),
        "fields": fields,
        "bibtex": render_bibtex("article" if pub else "misc", key, fields),
        "raw": doc,
    }


def search_crossref(query: str, rows: int) -> list[dict[str, Any]]:
    cr = Crossref()
    if looks_like_doi(query):
        try:
            item = cr.works(ids=normalize_doi(query)).get("message", {})
            return [candidate_from_crossref(item)] if item else []
        except Exception:
            pass
    items = cr.works(query_bibliographic=query, limit=rows).get("message", {}).get("items", [])
    return [candidate_from_crossref(item) for item in items]


def search_ads(query: str, options: Options, rows: int) -> list[dict[str, Any]]:
    if not options.ads_api_key:
        return []
    if looks_like_doi(query):
        ads_query = f'doi:"{normalize_doi(query)}"'
    elif looks_like_ads_bibcode(query):
        ads_query = f'bibcode:"{query}"'
    else:
        ads_query = query
    response = requests.get(
        ADS_API,
        params={"q": ads_query, "fl": "title,year,pubdate,bibcode,doi,pub,author,volume,page,identifier,score", "rows": rows},
        headers={"Authorization": f"Bearer {options.ads_api_key}", "User-Agent": USER_AGENT},
        timeout=options.timeout_s,
    )
    response.raise_for_status()
    docs = response.json().get("response", {}).get("docs", [])
    return [candidate_from_ads(doc) for doc in docs]


def rank_candidates(query: str, candidates: list[dict[str, Any]]) -> list[dict[str, Any]]:
    for candidate in candidates:
        candidate["match_score"] = token_overlap(query, candidate.get("title", ""))
        if looks_like_doi(query) and normalize_doi(query) in normalize_doi(candidate.get("doi", "")):
            candidate["match_score"] += 2.0
    return sorted(candidates, key=lambda row: (row.get("match_score", 0.0), row.get("score") or 0.0), reverse=True)


def merge_candidate_pair(crossref: dict[str, Any], ads: dict[str, Any]) -> dict[str, Any]:
    fields = dict(crossref.get("fields", {}))
    ads_fields = ads.get("fields", {})
    for key, value in ads_fields.items():
        if value and (not fields.get(key) or len(str(value)) > len(str(fields.get(key, ""))) and key in {"author", "pages"}):
            fields[key] = value
    if ads_fields.get("title") and token_overlap(ads_fields["title"], fields.get("title", "")) >= 0.8:
        fields["title"] = ads_fields["title"]
    if ads_fields.get("adsurl"):
        fields["adsurl"] = ads_fields["adsurl"]
    if ads_fields.get("eprint"):
        fields["eprint"] = ads_fields["eprint"]
        fields["archivePrefix"] = ads_fields.get("archivePrefix", "arXiv")
    entry_type = crossref.get("entry_type") or ads.get("entry_type") or "misc"
    title = fields.get("title", crossref.get("title", ads.get("title", "")))
    year = fields.get("year", crossref.get("year", ads.get("year", "")))
    authors = fields.get("author", "").split(" and ") if fields.get("author") else []
    key = make_key(authors, year, title)
    return {
        "source": "merged",
        "merged_sources": ["crossref", "ads"],
        "score": max(crossref.get("score") or 0.0, ads.get("score") or 0.0),
        "entry_type": entry_type,
        "key": key,
        "title": title,
        "year": year,
        "doi": fields.get("doi", ""),
        "bibcode": ads.get("bibcode", ""),
        "url": fields.get("url") or fields.get("adsurl", ""),
        "fields": fields,
        "bibtex": render_bibtex(entry_type, key, fields),
        "raw": {"crossref": crossref.get("raw"), "ads": ads.get("raw")},
    }


def add_merged_candidates(candidates: list[dict[str, Any]]) -> list[dict[str, Any]]:
    crossref_by_doi = {
        normalize_doi(candidate.get("doi")): candidate
        for candidate in candidates
        if candidate.get("source") == "crossref" and normalize_doi(candidate.get("doi"))
    }
    merged = []
    for candidate in candidates:
        if candidate.get("source") != "ads":
            continue
        doi = normalize_doi(candidate.get("doi", "").split(";")[0])
        if doi in crossref_by_doi:
            merged.append(merge_candidate_pair(crossref_by_doi[doi], candidate))
    return [*merged, *candidates]


def make_bibtex_from_query(query: str, options: Options, rows: int = 5) -> dict[str, Any]:
    candidates = []
    errors = []
    try:
        candidates.extend(search_crossref(query, rows))
    except Exception as exc:
        errors.append({"source": "crossref", "error": str(exc)})
    try:
        candidates.extend(search_ads(query, options, rows))
    except Exception as exc:
        errors.append({"source": "ads", "error": str(exc)})
    candidates = rank_candidates(query, add_merged_candidates(candidates))
    return {
        "query": query,
        "selected": candidates[0] if candidates else None,
        "candidates": candidates,
        "errors": errors,
    }
