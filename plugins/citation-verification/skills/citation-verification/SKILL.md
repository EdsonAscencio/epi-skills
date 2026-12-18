---
name: citation-verification
description: "Check that the references in a .bib file exist and that their metadata (title, first author, year) matches CrossRef, Europe PMC or OpenAlex, to catch fabricated or garbled citations. Use when asked to verify citations or references, check a .bib, or find hallucinated references, and after any AI-suggested reference. Does NOT check that a source supports a claim."
---

# Citation verification

Confirms that every entry of a BibTeX file **exists** and that its **metadata agrees** with
authoritative scholarly records. It targets the failure that hurts most at submission: fabricated,
hallucinated or garbled references, including references suggested by language models.

Backends, in resolution order:
1. **CrossRef**: DOI metadata.
2. **Europe PMC**: PubMed/MEDLINE, PMC and preprints; queried by PMID (from a `pmid`, `note` or
   `url` field), then DOI, then title. This is the biomedical layer.
3. **OpenAlex**: broad fallback by DOI or title.

The script only sends HTTPS GET requests to `api.crossref.org`, `www.ebi.ac.uk` and
`api.openalex.org`. It needs no API key and writes nothing except the `--output` file. If you set
`CITATION_VERIFY_EMAIL` (or pass `--email`), that address goes in the request headers so the APIs
route you to their "polite pool"; otherwise requests are anonymous.

## What it confirms and what it does not

| Confirms | Does not confirm |
|---|---|
| The work exists (the DOI resolves, or the title and author are found) | That the work supports the sentence it is cited for |
| Title, first author and year agree with the record | That the best or correct edition is cited |
| Fabricated DOIs and invented titles are caught | That the finding is described correctly |

A ✔ means "this reference is real and its metadata is right", never "this citation backs the
sentence". The claim-level check still requires reading the source.

## How to run

Requires Python 3.10+ and `requests`.

```bash
python3 scripts/verify_citations.py refs.bib
python3 scripts/verify_citations.py refs.bib --output report.md --verbose
python3 scripts/verify_citations.py refs.bib --format-only   # offline structural check, no network
```

Exit code is 1 when any entry is `not_found` or `mismatch`, otherwise 0.

### Verdicts

| Label | Meaning | Action |
|---|---|---|
| `✔ metadata_verified` (score ≥ 0.90) | Exists; title, author and year agree | Trust the existence; still check the claim |
| `△ partial` (0.70–0.90) | Exists but metadata differs | Check by hand; often preprint vs published or a truncated author list |
| `✗ low_match` (0.45–0.70) | Resolves to a different-looking record | Probably the wrong entry; fix it |
| `✗ mismatch` (< 0.45) | No good match | Possibly fabricated or badly garbled |
| `✗ not_found` | Nothing in CrossRef, Europe PMC or OpenAlex | Fabricated, or a genuinely unindexed venue |

## Workflow when invoked

1. Find the manuscript's `.bib`, or extract its reference list into one.
2. Run the script with `--output report.md`.
3. Read the report's "Needs attention" section first.
4. For each flagged entry, find the canonical record (DOI, publisher page, PubMed), correct the
   `.bib`, and re-run. Never invent a fix for a `not_found`: report it as possibly fabricated.
5. Tell the user that claim support was not checked.

## Limits

- Never invent a DOI or adjust metadata to make a check pass.
- Preprints without a DOI rely on the OpenAlex title search; `partial` is expected there.
- Some regional and non-English journals are poorly indexed; a `not_found` for such a venue means
  "verify by hand", not "fake".
