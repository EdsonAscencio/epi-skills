#!/usr/bin/env python3
"""
Citation verification for academic manuscripts — existence + metadata check.

Rewritten (lean, dependency-light) from the citation-verification skill of the
claude-scholar plugin (https://github.com/Galaxy-Dawn/claude-scholar, MIT licence). Uses ONLY the standard library + `requests` (no arxiv /
semanticscholar / bibtexparser wrapper libraries required). Queries CrossRef, Europe PMC
(PubMed/MEDLINE + PMC) and OpenAlex directly via their free, key-less REST APIs.

WHAT IT DOES (and does NOT do):
  ✔ Catches fabricated / hallucinated references (DOI or title that resolves to nothing).
  ✔ Catches garbled metadata (wrong year, author surnames that do not match, mangled title).
  ✘ Does NOT verify that the cited paper supports the claim you attached to it.
    A "metadata-verified" result means the paper EXISTS and its title/author/year agree
    — never that it says what your sentence says it says. Treat ✔ as a lead, not a verdict.

Usage:
    python3 verify_citations.py refs.bib
    python3 verify_citations.py refs.bib --output report.md --verbose
    python3 verify_citations.py refs.bib --format-only        # offline structural check only
    python3 verify_citations.py refs.bib --email you@uni.edu  # API polite pool
    (or set CITATION_VERIFY_EMAIL; without an email the APIs are queried anonymously)

Exit code 0 if no entry is "not_found" / "mismatch"; 1 otherwise.
"""

import argparse
import os
import re
import sys
import time
from difflib import SequenceMatcher

try:
    import requests
except ImportError:
    sys.exit("ERROR: this script needs `requests`. Install with: pip install requests")

# Network surface is intentionally limited to these three trusted, key-less scholarly APIs.
CROSSREF = "https://api.crossref.org/works/"
OPENALEX = "https://api.openalex.org/works"
EUROPEPMC = "https://www.ebi.ac.uk/europepmc/webservices/rest/search"  # PubMed/MEDLINE + PMC
DEFAULT_EMAIL = os.environ.get("CITATION_VERIFY_EMAIL")  # optional, API "polite pool" only

REQUIRED_FIELDS = {
    "article": ["author", "title", "journal", "year"],
    "inproceedings": ["author", "title", "booktitle", "year"],
    "incollection": ["author", "title", "booktitle", "year"],
    "book": ["title", "publisher", "year"],
    "phdthesis": ["author", "title", "school", "year"],
    "mastersthesis": ["author", "title", "school", "year"],
    "techreport": ["author", "title", "institution", "year"],
    "misc": ["title"],
}


# --------------------------------------------------------------------------- #
# Minimal BibTeX parser (no external dependency)
# --------------------------------------------------------------------------- #
def parse_bib(text):
    """Very small BibTeX parser. Returns list of dicts with keys: _type, _key, <fields>."""
    entries = []
    # Find @type{key, ... } blocks by brace-matching.
    for m in re.finditer(r"@(\w+)\s*\{", text):
        etype = m.group(1).lower()
        if etype in ("comment", "preamble", "string"):
            continue
        i = m.end()
        depth = 1
        while i < len(text) and depth:
            if text[i] == "{":
                depth += 1
            elif text[i] == "}":
                depth -= 1
            i += 1
        body = text[m.end():i - 1]
        comma = body.find(",")
        if comma == -1:
            continue
        key = body[:comma].strip()
        fields = _parse_fields(body[comma + 1:])
        fields["_type"] = etype
        fields["_key"] = key
        entries.append(fields)
    return entries


def _parse_fields(body):
    fields, i, n = {}, 0, len(body)
    while i < n:
        eq = body.find("=", i)
        if eq == -1:
            break
        name = body[i:eq].strip().strip(",").lower()
        j = eq + 1
        while j < n and body[j] in " \t\r\n":
            j += 1
        if j >= n:
            break
        if body[j] == "{":
            depth, k = 1, j + 1
            while k < n and depth:
                if body[k] == "{":
                    depth += 1
                elif body[k] == "}":
                    depth -= 1
                k += 1
            val, i = body[j + 1:k - 1], k
        elif body[j] == '"':
            depth, k = 0, j + 1
            while k < n and (body[k] != '"' or depth > 0):
                if body[k] == "{":
                    depth += 1
                elif body[k] == "}":
                    depth -= 1
                k += 1
            val, i = body[j + 1:k], k + 1
        else:
            k = j
            while k < n and body[k] not in ",\n":
                k += 1
            val, i = body[j:k], k
        if name:
            fields[name] = re.sub(r"\s+", " ", val.replace("{", "").replace("}", "")).strip()
        nxt = body.find(",", i)
        i = nxt + 1 if nxt != -1 else n
    return fields


# --------------------------------------------------------------------------- #
# Layer 1 — structural / format checks (offline)
# --------------------------------------------------------------------------- #
def format_errors(e):
    errs = []
    req = REQUIRED_FIELDS.get(e.get("_type", "misc"), ["title"])
    for f in req:
        if not e.get(f, "").strip():
            errs.append(f"missing required field: {f}")
    if e.get("year"):
        y = e["year"].strip()
        if not (y.isdigit() and len(y) == 4):
            errs.append(f"malformed year: {y}")
        elif not (1800 <= int(y) <= 2100):
            errs.append(f"year out of range: {y}")
    if e.get("doi") and not _norm_doi(e["doi"]).startswith("10."):
        errs.append(f"malformed DOI: {e['doi']}")
    return errs


# --------------------------------------------------------------------------- #
# Layer 2 — existence lookup (CrossRef by DOI, OpenAlex by DOI then title)
# --------------------------------------------------------------------------- #
def _headers(email):
    if not email:
        return {"User-Agent": "citation-verification/1.0"}
    return {"User-Agent": f"citation-verification/1.0 (mailto:{email})"}


def _norm_doi(doi):
    return re.sub(r"^https?://(dx\.)?doi\.org/", "", doi.strip(), flags=re.I)


def crossref_by_doi(doi, email):
    try:
        r = requests.get(CROSSREF + _norm_doi(doi), headers=_headers(email), timeout=15)
        if r.status_code != 200:
            return None
        m = r.json().get("message", {})
        return {
            "title": (m.get("title") or [""])[0],
            "authors": [f"{a.get('given','')} {a.get('family','')}".strip()
                        for a in m.get("author", [])],
            "year": (m.get("issued", {}).get("date-parts", [[None]])[0] or [None])[0],
            "venue": (m.get("container-title") or [""])[0],
            "source": "crossref",
        }
    except (requests.RequestException, ValueError, KeyError, IndexError, TypeError,
            AttributeError):
        return None


def openalex_lookup(doi, title, email):
    try:
        if doi:
            url = f"{OPENALEX}/doi:{_norm_doi(doi)}"
            r = requests.get(url, params={"mailto": email} if email else {}, timeout=15)
            work = r.json() if r.status_code == 200 else None
        else:
            r = requests.get(OPENALEX, params={"search": title, "per_page": 1, **({"mailto": email} if email else {})},
                             timeout=15)
            results = r.json().get("results", []) if r.status_code == 200 else []
            work = results[0] if results else None
        if not work:
            return None
        return {
            "title": work.get("display_name", "") or "",
            "authors": [a["author"]["display_name"] for a in work.get("authorships", [])
                        if a.get("author")],
            "year": work.get("publication_year"),
            "venue": ((work.get("primary_location") or {}).get("source") or {}).get("display_name", ""),
            "source": "openalex",
        }
    except (requests.RequestException, ValueError, KeyError):
        return None


def europepmc_lookup(doi, pmid, title, email):
    """Europe PMC: PubMed/MEDLINE + PMC + preprints. Query by PMID, DOI, then title."""
    if pmid:
        query = f"EXT_ID:{pmid} AND SRC:MED"
    elif doi:
        query = f'DOI:"{_norm_doi(doi)}"'
    elif title:
        query = 'TITLE:"{}"'.format(title.replace('"', '\\"'))
    else:
        return None
    try:
        r = requests.get(EUROPEPMC, headers=_headers(email), timeout=15,
                         params={"query": query, "format": "json", "pageSize": 1})
        if r.status_code != 200:
            return None
        results = r.json().get("resultList", {}).get("result", [])
        if not results:
            return None
        w = results[0]
        # authorString is "Zhu N, de la Cruz J" — the surname is every token of a piece
        # except a trailing initials token.
        authors = []
        for piece in (w.get("authorString") or "").rstrip(".").split(","):
            tokens = piece.split()
            if len(tokens) > 1 and re.fullmatch(r"[A-Z][A-Z.\-]{0,5}", tokens[-1]):
                tokens = tokens[:-1]
            if tokens:
                authors.append(" ".join(tokens))
        yr = w.get("pubYear")
        return {
            "title": (w.get("title") or "").rstrip("."),
            "authors": authors,
            "year": int(yr) if yr and str(yr).isdigit() else None,
            "venue": w.get("journalTitle", ""),
            "source": "europepmc" + (f" (PMID {w['pmid']})" if w.get("pmid") else ""),
        }
    except (requests.RequestException, ValueError, KeyError):
        return None


def _pmid(entry):
    """Extract a PMID from a pmid/note/eprint/url field if present."""
    if entry.get("pmid"):
        m = re.search(r"\d+", entry["pmid"])
        return m.group() if m else None
    for f in ("note", "eprint", "url", "annote"):
        v = entry.get(f, "")
        m = (re.search(r"pmid[:/ ]?\s*(\d+)", v, re.I)
             or re.search(r"pubmed\.ncbi\.nlm\.nih\.gov/(\d+)", v, re.I))
        if m:
            return m.group(1)
    return None


def lookup(entry, email):
    """Resolve an entry against, in order: CrossRef (DOI) → Europe PMC (PMID/DOI/title,
    biomedical-first) → OpenAlex (DOI/title). First confident hit wins."""
    doi, title, pmid = entry.get("doi", ""), entry.get("title", ""), _pmid(entry)
    if doi:                                          # authoritative DOI metadata
        hit = crossref_by_doi(doi, email)
        if hit:
            return hit
    if pmid:                                         # exact biomedical id
        hit = europepmc_lookup(None, pmid, None, email)
        if hit:
            return hit
    if doi:                                          # DOI cross-check on the biomedical/broad layers
        hit = europepmc_lookup(doi, None, None, email) or openalex_lookup(doi, None, email)
        if hit:
            return hit
    if title:                                        # title search, biomedical source first
        hit = europepmc_lookup(None, None, title, email) or openalex_lookup(None, title, email)
        if hit:
            return hit
    return None


# --------------------------------------------------------------------------- #
# Layer 3/4 — metadata match + honest verdict
# --------------------------------------------------------------------------- #
def _norm(s):
    return " ".join(re.sub(r"[^\w\s]", "", (s or "").lower()).split())


def _last_name(a):
    # "Last, First" -> surname is before the comma; "First Last" -> surname is last token.
    a = a.strip()
    if "," in a:
        return a.split(",")[0].strip().split()[-1].lower() if a.split(",")[0].strip() else ""
    return a.split()[-1].lower() if a.split() else ""


def match_score(entry, api):
    parts, weights = {}, {"title": 0.5, "authors": 0.3, "year": 0.2}
    if entry.get("title") and api.get("title"):
        parts["title"] = SequenceMatcher(None, _norm(entry["title"]), _norm(api["title"])).ratio()
    if entry.get("author") and api.get("authors"):
        # Recall of the ENTRY's authors against ground truth — robust to truncated
        # / "et al." author lists (the API record often has more authors than the .bib).
        bib_last = {_last_name(a) for a in re.split(r"\s+and\s+", entry["author"], flags=re.I)
                    if _last_name(a)}
        api_last = {_last_name(a) for a in api["authors"]}
        parts["authors"] = len(bib_last & api_last) / max(1, len(bib_last))
    if entry.get("year") and api.get("year"):
        try:
            parts["year"] = 1.0 if abs(int(entry["year"]) - int(api["year"])) <= 1 else 0.0
        except (ValueError, TypeError):
            pass
    num = sum(parts[k] * weights[k] for k in parts)
    den = sum(weights[k] for k in parts)
    return num / den if den else 0.0


def verdict(score):
    if score >= 0.90:
        return "metadata_verified", "✔ exists; title/author/year agree (claim NOT checked)"
    if score >= 0.70:
        return "partial", "△ exists but metadata differs — confirm manually"
    if score >= 0.45:
        return "low_match", "✗ resolves to a different-looking record — likely wrong entry"
    return "mismatch", "✗ no good match — possibly fabricated or badly garbled"


# --------------------------------------------------------------------------- #
def verify(entry, args):
    key = entry.get("_key", "?")
    fmt = [] if args.api_only else format_errors(entry)
    if args.format_only:
        return dict(key=key, status="format_only", score=0.0, fmt=fmt, src=None,
                    msg="format check only (no API lookup)")
    api = lookup(entry, args.email)
    if not api:
        return dict(key=key, status="not_found", score=0.0, fmt=fmt, src=None,
                    msg="✗ NOT FOUND on CrossRef, Europe PMC, or OpenAlex — fabricated or unindexed")
    sc = match_score(entry, api)
    status, msg = verdict(sc)
    return dict(key=key, status=status, score=sc, fmt=fmt, src=api["source"], msg=msg)


def report(results, fh):
    n = len(results)
    def c(*s): return sum(1 for r in results if r["status"] in s)
    fh.write("# Citation Verification Report\n\n")
    fh.write("> **Scope:** confirms each reference EXISTS and its metadata "
             "(title/author/year) agrees with CrossRef, Europe PMC (PubMed/MEDLINE), or "
             "OpenAlex. It does **not** verify the source supports your claim — read the "
             "paper for that.\n\n")
    fh.write(f"- Total references: **{n}**\n")
    fh.write(f"- ✔ metadata-verified: {c('metadata_verified')}\n")
    fh.write(f"- △ partial / confirm manually: {c('partial')}\n")
    fh.write(f"- ✗ low-match / mismatch / not-found: {c('low_match','mismatch','not_found')}\n\n")
    fh.write("## Needs attention\n\n")
    flagged = [r for r in results if r["status"] in ("low_match", "mismatch", "not_found", "partial")]
    if not flagged:
        fh.write("_None — all references resolved with strong metadata agreement._\n")
    for r in flagged:
        fh.write(f"- `{r['key']}` — {r['msg']} (score {r['score']:.2f}"
                 + (f", via {r['src']}" if r["src"] else "") + ")\n")
        for e in r["fmt"]:
            fh.write(f"    - format: {e}\n")
    fh.write("\n## All entries\n\n")
    for r in results:
        fh.write(f"- `{r['key']}` — {r['status']} ({r['score']:.2f}) {r['msg']}\n")


def main():
    p = argparse.ArgumentParser(description="Verify .bib references exist & metadata matches.")
    p.add_argument("input_file", help="BibTeX (.bib) file")
    p.add_argument("--output", help="write a Markdown report to this path")
    p.add_argument("--verbose", action="store_true")
    p.add_argument("--format-only", action="store_true", help="offline structural checks only")
    p.add_argument("--api-only", action="store_true", help="skip offline format checks")
    p.add_argument("--email", default=DEFAULT_EMAIL,
                   help="contact email for the API polite pool (default: $CITATION_VERIFY_EMAIL)")
    args = p.parse_args()

    try:
        text = open(args.input_file, encoding="utf-8").read()
    except OSError as e:
        sys.exit(f"ERROR: cannot read {args.input_file}: {e}")

    entries = parse_bib(text)
    if not entries:
        sys.exit("No BibTeX entries found.")
    print(f"Parsed {len(entries)} entries from {args.input_file}\n")

    results = []
    for i, e in enumerate(entries, 1):
        r = verify(e, args)
        results.append(r)
        icon = {"metadata_verified": "✔", "partial": "△", "format_only": "·"}.get(r["status"], "✗")
        print(f"[{i}/{len(entries)}] {icon} {r['key']}: {r['msg']}")
        if args.verbose and r["fmt"]:
            for x in r["fmt"]:
                print(f"        format: {x}")
        if not args.format_only:
            time.sleep(0.4)  # be polite to the APIs

    print("\n— claim-support is NOT checked; ✔ means the paper exists & metadata agrees only —")

    if args.output:
        with open(args.output, "w", encoding="utf-8") as fh:
            report(results, fh)
        print(f"Report written to {args.output}")

    bad = sum(1 for r in results if r["status"] in ("not_found", "mismatch"))
    return 1 if bad else 0


if __name__ == "__main__":
    sys.exit(main())
