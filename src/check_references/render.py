from __future__ import annotations

import html
import json
import re
from typing import Any


def h(text: Any) -> str:
    return html.escape("" if text is None else str(text))


def badge(ok: bool, label: str) -> str:
    cls = "ok" if ok else "bad"
    symbol = "✓" if ok else "✕"
    return f'<span class="badge {cls}"><span class="box">{symbol}</span>{h(label)}</span>'


def doi_href(doi: str) -> str:
    doi = re.sub(r"^https?://(dx\.)?doi\.org/", "", doi.strip(), flags=re.I)
    return f"https://doi.org/{doi}" if doi else ""


def ads_href(bibcode: str) -> str:
    return f"https://ui.adsabs.harvard.edu/abs/{bibcode}" if bibcode else ""


def arxiv_href(arxiv_id: str) -> str:
    arxiv_id = arxiv_id.strip()
    return f"https://arxiv.org/abs/{arxiv_id}" if arxiv_id else ""


def link(label: str, url: str) -> str:
    return f"<a href='{h(url)}' target='_blank' rel='noopener'>{h(label)}</a>"


def render_value(key: str, value: Any) -> str:
    if value in (None, "", []):
        return ""
    text = str(value)
    if key == "doi":
        parts = [part.strip() for part in text.split(";") if part.strip()]
        return "; ".join(link(part, doi_href(part)) for part in parts)
    if key == "bibcode":
        return link(text, ads_href(text))
    if key in {"url", "arxiv_url", "final_url"}:
        return link(text, text)
    if key == "arxiv":
        return link(text, arxiv_href(text))
    if re.match(r"^https?://", text):
        return link(text, text)
    return h(value)


def render_links(links: list[dict[str, str]]) -> str:
    if not links:
        return "<p class='muted'>No external links found.</p>"
    return "<div class='links'>" + "".join(link(item["label"], item["url"]) for item in links) + "</div>"


def render_source(name: str, source: dict[str, Any], checks: dict[str, Any]) -> str:
    rows = []
    for key in ["found", "title", "year", "journal", "volume", "pages", "doi", "bibcode", "url", "arxiv", "arxiv_url", "query", "error"]:
        value = source.get(key)
        if value not in (None, "", []):
            rows.append(f"<dt>{h(key)}</dt><dd>{render_value(key, value)}</dd>")
    check_rows = []
    for row in checks.get("checks", []):
        check_rows.append(
            "<tr>"
            f"<td>{badge(bool(row['ok']), row['field'])}</td>"
            f"<td>{render_value(row['field'], row.get('bib'))}</td>"
            f"<td>{render_value(row['field'], row.get('source'))}</td>"
            "</tr>"
        )
    source_html = "<dl>" + "".join(rows) + "</dl>" if rows else "<p class='muted'>Not checked.</p>"
    table = (
        "<table><thead><tr><th>Field</th><th>BibTeX</th><th>Source</th></tr></thead><tbody>"
        + "".join(check_rows)
        + "</tbody></table>"
        if check_rows
        else ""
    )
    return f"<section class='source'><h4>{h(name)}</h4>{source_html}{table}</section>"


def render_html_report(report: dict[str, Any]) -> str:
    css = """
:root { color-scheme: light; }
body { margin: 0; font-family: -apple-system, BlinkMacSystemFont, "Segoe UI", sans-serif; color: #182026; background: #f6f7f9; }
header { position: sticky; top: 0; z-index: 2; padding: 16px 24px; background: #ffffff; border-bottom: 1px solid #dce1e7; display: flex; justify-content: space-between; gap: 16px; align-items: center; }
h1 { margin: 0; font-size: 20px; }
main { padding: 18px 24px 32px; }
.summary { display: flex; gap: 10px; flex-wrap: wrap; color: #53606b; }
.entry { background: #fff; border: 1px solid #dce1e7; border-radius: 8px; margin: 14px 0; overflow: hidden; }
.entry-head { display: grid; grid-template-columns: 1fr auto auto; gap: 12px; align-items: center; padding: 12px 14px; border-bottom: 1px solid #edf0f3; }
.key { font: 700 13px ui-monospace, SFMono-Regular, Menlo, monospace; }
.type { color: #66727d; font-size: 13px; }
.overall.ok { color: #0b7a3b; }
.overall.bad { color: #b42318; }
button { border: 1px solid #cbd3db; background: #fff; border-radius: 6px; padding: 5px 9px; cursor: pointer; }
button:hover { background: #f2f5f7; }
.body { display: grid; grid-template-columns: minmax(280px, 0.85fr) minmax(420px, 1.3fr); gap: 0; }
.left, .right { padding: 14px; }
.left { border-right: 1px solid #edf0f3; }
pre { white-space: pre-wrap; word-break: break-word; margin: 8px 0 0; background: #101820; color: #e8edf2; padding: 12px; border-radius: 6px; font-size: 12px; }
.links { display: flex; flex-wrap: wrap; gap: 7px; margin: 10px 0 12px; }
.links a { border: 1px solid #cbd3db; border-radius: 999px; padding: 4px 9px; color: #1b5a8a; text-decoration: none; font-size: 12px; background: #f8fbfd; }
.links a:hover { text-decoration: underline; }
.badge { display: inline-flex; align-items: center; gap: 4px; border-radius: 999px; padding: 3px 8px; font-size: 12px; border: 1px solid transparent; margin: 2px 4px 2px 0; }
.badge.ok { background: #e9f8ef; color: #0b7a3b; border-color: #b7e5c6; }
.badge.bad { background: #fdecec; color: #b42318; border-color: #f3b9b4; }
.box { font-weight: 800; }
.source { margin-bottom: 14px; }
.source h4 { margin: 0 0 8px; }
dl { margin: 0 0 8px; display: grid; grid-template-columns: 82px 1fr; gap: 4px 10px; font-size: 13px; }
dt { color: #66727d; }
dd { margin: 0; overflow-wrap: anywhere; }
table { width: 100%; border-collapse: collapse; font-size: 12px; }
th, td { text-align: left; border-top: 1px solid #edf0f3; padding: 5px 6px; vertical-align: top; }
.muted { color: #66727d; font-size: 13px; }
.manual { display: flex; gap: 6px; align-items: center; justify-content: flex-end; }
.manual span { font-size: 12px; color: #66727d; min-width: 88px; text-align: right; }
@media (max-width: 900px) {
  .body { grid-template-columns: 1fr; }
  .left { border-right: 0; border-bottom: 1px solid #edf0f3; }
  .entry-head { grid-template-columns: 1fr; }
  .manual { justify-content: flex-start; }
}
"""
    script = """
function setManual(key, value) {
  localStorage.setItem("check-references:" + key, value);
  refreshManual(key);
}
function refreshManual(key) {
  const value = localStorage.getItem("check-references:" + key) || "unmarked";
  const el = document.querySelector("[data-manual='" + CSS.escape(key) + "']");
  if (el) el.textContent = value;
}
window.addEventListener("DOMContentLoaded", () => {
  document.querySelectorAll("[data-key]").forEach(el => refreshManual(el.dataset.key));
});
"""
    summary = report["summary"]
    out = [
        "<!doctype html><html><head><meta charset='utf-8'>",
        "<title>Reference Check Report</title>",
        f"<style>{css}</style><script>{script}</script></head><body>",
        "<header><div><h1>Reference Check Report</h1>"
        f"<div class='summary'><span>{h(report['bibtex_file'])}</span><span>{summary['ok']} OK</span><span>{summary['check']} CHECK</span><span>{summary['total']} total</span></div></div></header>",
        "<main>",
    ]
    for row in report["entries"]:
        ok = row["status"] == "ok"
        crossref_valid = row["checks"]["crossref"].get("valid", False)
        ads_valid = row["checks"]["ads"].get("valid", False)
        web_valid = row["checks"]["web"].get("valid", False)
        badges = [
            badge(crossref_valid, "Crossref"),
            badge(ads_valid, "ADS"),
            badge(web_valid, "Web") if row["checks"]["web"].get("checked") else "",
        ]
        key = row["key"]
        out.append(f"<article class='entry' data-key='{h(key)}'>")
        out.append(
            "<div class='entry-head'>"
            f"<div><span class='key'>{h(key)}</span> <span class='type'>{h(row['entry_type'])}</span></div>"
            f"<strong class='overall {'ok' if ok else 'bad'}'>{'OK' if ok else 'CHECK'}</strong>"
            "<div class='manual'>"
            f"<span data-manual='{h(key)}'>unmarked</span>"
            f"<button onclick=\"setManual('{h(key)}','accepted')\">Accept</button>"
            f"<button onclick=\"setManual('{h(key)}','needs edit')\">Needs Edit</button>"
            "</div></div>"
        )
        out.append("<div class='body'><div class='left'>")
        out.append("".join(badges))
        out.append(render_links(row["links"]))
        out.append("<h4>BibTeX</h4><pre>" + h(row["raw_bibtex"]) + "</pre>")
        out.append("</div><div class='right'>")
        out.append(render_source("Crossref", row["sources"]["crossref"], row["checks"]["crossref"]))
        out.append(render_source("NASA ADS", row["sources"]["ads"], row["checks"]["ads"]))
        out.append(render_source("Web", row["sources"]["web"], {"checks": []}))
        out.append("</div></div></article>")
    out.append("<script type='application/json' id='reference-report-json'>" + h(json.dumps(report)) + "</script>")
    out.append("</main></body></html>")
    return "\n".join(out)
