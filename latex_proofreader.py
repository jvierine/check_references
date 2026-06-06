#!/usr/bin/env python3
from __future__ import annotations

import argparse
import json
import os
import re
import sys
from dataclasses import dataclass
from pathlib import Path
from typing import Any

import bibtexparser
from openai import OpenAI


DEFAULT_MODEL = "gpt-4.1-mini"
SYSTEM_PROMPT = """You are a careful scientific LaTeX proofreader.
Your job is to improve prose without changing scientific content.
Flag contradictions, unsupported claims, wrong citations, missing citations,
and likely hallucinated references. Do not invent facts or bibliography.
Respect LaTeX syntax and macros. Prefer small local prose edits.

Return only JSON with this shape:
{
  "summary": "one paragraph",
  "prose_fixes": [
    {
      "line": 123,
      "severity": "low|medium|high",
      "original": "short exact excerpt",
      "suggested": "replacement text",
      "reason": "brief reason"
    }
  ],
  "contradictions": [
    {
      "line": 123,
      "severity": "medium|high",
      "text": "short excerpt",
      "issue": "why it appears contradictory",
      "check_against": "other line/section/context if available"
    }
  ],
  "citation_issues": [
    {
      "line": 123,
      "severity": "low|medium|high",
      "citation": "bibkey or claim",
      "issue": "missing key, weak support, wrong source, or hallucination risk",
      "evidence": "what in the provided bibtex/reference report supports the flag"
    }
  ],
  "latex_issues": [
    {
      "line": 123,
      "severity": "low|medium|high",
      "text": "short excerpt",
      "issue": "LaTeX syntax or style issue"
    }
  ]
}
If a category has no findings, return an empty list for it.
"""


@dataclass
class Chunk:
    index: int
    start_line: int
    end_line: int
    text: str


def read_text(path: Path) -> str:
    return path.read_text(encoding="utf-8")


def load_bib_keys(path: Path | None) -> set[str]:
    if not path:
        return set()
    db = bibtexparser.loads(read_text(path))
    return {entry.get("ID", "") for entry in db.entries if entry.get("ID")}


def load_reference_report(path: Path | None) -> dict[str, Any]:
    if not path or not path.exists():
        return {}
    return json.loads(read_text(path))


def citation_keys(text: str) -> set[str]:
    keys: set[str] = set()
    for match in re.finditer(r"\\(?:cite|citep|citet|textcite)\w*\s*(?:\[[^\]]*\]\s*){0,2}\{([^}]*)\}", text):
        for key in match.group(1).split(","):
            clean = key.strip()
            if clean:
                keys.add(clean)
    return keys


def line_numbered(text: str, start_line: int) -> str:
    lines = []
    for offset, line in enumerate(text.splitlines(), start_line):
        lines.append(f"{offset:05d}: {line}")
    return "\n".join(lines)


def make_chunks(text: str, max_chars: int) -> list[Chunk]:
    lines = text.splitlines()
    starts = [0]
    for idx, line in enumerate(lines):
        if idx and re.match(r"\\(?:section|subsection|subsubsection)\{", line):
            starts.append(idx)
    starts.append(len(lines))

    chunks: list[Chunk] = []
    current: list[str] = []
    current_start = 0
    for part_start, part_end in zip(starts, starts[1:]):
        part = "\n".join(lines[part_start:part_end])
        if not current:
            current_start = part_start
        if current and sum(len(x) + 1 for x in current) + len(part) > max_chars:
            chunk_text = "\n".join(current)
            chunks.append(Chunk(len(chunks), current_start + 1, current_start + len(chunk_text.splitlines()), chunk_text))
            current = [part]
            current_start = part_start
        else:
            current.append(part)
    if current:
        chunk_text = "\n".join(current)
        chunks.append(Chunk(len(chunks), current_start + 1, current_start + len(chunk_text.splitlines()), chunk_text))
    return chunks


def reference_context(keys: set[str], bib_keys: set[str], report: dict[str, Any]) -> str:
    missing = sorted(keys - bib_keys) if bib_keys else []
    entries = {entry.get("key"): entry for entry in report.get("entries", []) if entry.get("key")}
    relevant = []
    for key in sorted(keys):
        row = entries.get(key)
        if row:
            relevant.append(
                {
                    "key": key,
                    "status": row.get("status"),
                    "title": row.get("bibtex", {}).get("title"),
                    "year": row.get("bibtex", {}).get("year"),
                    "checks": row.get("checks"),
                }
            )
    return json.dumps({"cited_keys": sorted(keys), "missing_bibtex_keys": missing, "reference_report_entries": relevant}, indent=2)


def call_model(client: OpenAI, model: str, chunk: Chunk, ref_context: str) -> dict[str, Any]:
    user_prompt = f"""Proofread this LaTeX chunk.

Focus on:
- prose fixes only, without substantial content changes
- contradictions internal to this chunk or with the citation/reference context
- wrong citations, missing citations, or AI-hallucinated references
- LaTeX syntax problems

Reference context:
{ref_context}

LaTeX with line numbers:
{line_numbered(chunk.text, chunk.start_line)}
"""
    response = client.responses.create(
        model=model,
        input=[
            {"role": "system", "content": SYSTEM_PROMPT},
            {"role": "user", "content": user_prompt},
        ],
        temperature=0,
    )
    raw = response.output_text
    try:
        parsed = parse_model_json(raw)
    except json.JSONDecodeError:
        parsed = {"summary": "Model returned non-JSON output.", "raw_output": raw, "prose_fixes": [], "contradictions": [], "citation_issues": [], "latex_issues": []}
    parsed = normalize_result(parsed)
    parsed["chunk_index"] = chunk.index
    parsed["start_line"] = chunk.start_line
    parsed["end_line"] = chunk.end_line
    return parsed


def normalize_result(parsed: dict[str, Any]) -> dict[str, Any]:
    citation_issues = []
    for item in parsed.get("citation_issues", []) or []:
        issue = str(item.get("issue", "")).lower()
        if "no issue" in issue or "appropriate" in issue:
            continue
        citation_issues.append(item)
    parsed["citation_issues"] = citation_issues
    return parsed


def parse_model_json(raw: str) -> dict[str, Any]:
    text = raw.strip()
    fence = re.search(r"```(?:json)?\s*(.*?)```", text, flags=re.S)
    if fence:
        text = fence.group(1).strip()
    if not text.startswith("{"):
        start = text.find("{")
        end = text.rfind("}")
        if start != -1 and end != -1 and end > start:
            text = text[start : end + 1]
    try:
        return json.loads(text)
    except json.JSONDecodeError:
        # Models sometimes preserve our zero-padded line labels as JSON numbers
        # like 00226, which is not valid JSON. Repair only "line" fields.
        repaired = re.sub(r'("line"\s*:\s*)0+([0-9]+)', r"\1\2", text)

        def even_latex_escapes(match: re.Match[str]) -> str:
            slashes = match.group(1)
            char = match.group(2)
            if len(slashes) % 2:
                slashes += "\\"
            return slashes + char

        repaired = re.sub(r'(\\+)([^"\\/bfnrtu])', even_latex_escapes, repaired)
        return json.loads(repaired)


def markdown_report(results: list[dict[str, Any]]) -> str:
    out = ["# LaTeX Proofreading Report", ""]
    for result in results:
        out.append(f"## Chunk {result['chunk_index']} Lines {result['start_line']}-{result['end_line']}")
        out.append("")
        out.append(str(result.get("summary", "")).strip())
        out.append("")
        for section, title in [
            ("prose_fixes", "Prose Fixes"),
            ("contradictions", "Contradictions"),
            ("citation_issues", "Citation Issues"),
            ("latex_issues", "LaTeX Issues"),
        ]:
            items = result.get(section, []) or []
            out.append(f"### {title}")
            if not items:
                out.append("- None")
            for item in items:
                line = item.get("line", "?")
                severity = item.get("severity", "?")
                detail = item.get("reason") or item.get("issue") or ""
                excerpt = item.get("original") or item.get("text") or item.get("citation") or ""
                suggested = item.get("suggested")
                out.append(f"- line {line} [{severity}]: {detail}")
                if excerpt:
                    out.append(f"  - excerpt: `{excerpt}`")
                if suggested:
                    out.append(f"  - suggested: `{suggested}`")
            out.append("")
    return "\n".join(out)


def parse_args(argv: list[str] | None = None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="Use OpenAI to proofread a LaTeX document without applying edits.")
    parser.add_argument("latex", type=Path, help="LaTeX file to proofread.")
    parser.add_argument("--bibtex", type=Path, help="BibTeX file for citation-key checks.")
    parser.add_argument("--reference-report", type=Path, help="check-references report.json for citation validation context.")
    parser.add_argument("--out", type=Path, default=Path("latex_proofread_report.md"), help="Markdown report path.")
    parser.add_argument("--json-out", type=Path, help="Optional raw JSON report path.")
    parser.add_argument("--model", default=os.environ.get("OPENAI_PROOFREAD_MODEL", DEFAULT_MODEL))
    parser.add_argument("--max-chars", type=int, default=14000, help="Approximate maximum characters per model chunk.")
    parser.add_argument("--max-chunks", type=int, help="Limit chunks for smoke tests.")
    return parser.parse_args(argv)


def main(argv: list[str] | None = None) -> int:
    args = parse_args(argv)
    if not os.environ.get("OPENAI_API_KEY"):
        raise SystemExit("OPENAI_API_KEY is not set. Export it in the environment; do not put it in a file.")
    text = read_text(args.latex)
    bib_keys = load_bib_keys(args.bibtex)
    report = load_reference_report(args.reference_report)
    chunks = make_chunks(text, args.max_chars)
    if args.max_chunks is not None:
        chunks = chunks[: args.max_chunks]
    client = OpenAI()
    results = []
    for chunk in chunks:
        keys = citation_keys(chunk.text)
        refs = reference_context(keys, bib_keys, report)
        print(f"proofreading chunk {chunk.index + 1}/{len(chunks)} lines {chunk.start_line}-{chunk.end_line}", file=sys.stderr)
        results.append(call_model(client, args.model, chunk, refs))
    args.out.write_text(markdown_report(results), encoding="utf-8")
    if args.json_out:
        args.json_out.write_text(json.dumps(results, indent=2, sort_keys=True), encoding="utf-8")
    print(f"wrote {args.out}")
    if args.json_out:
        print(f"wrote {args.json_out}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
