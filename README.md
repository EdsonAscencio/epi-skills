# epi-skills

Claude Code plugins for research integrity in epidemiology and other quantitative research.

| Plugin | What it does |
|---|---|
| `figure-provenance` | Writes a `.prov.json` sidecar next to each figure (commit, environment, seed, inputs, recipe) and provides a gate that fails a build when a figure has no sidecar or changed after it was recorded. |
| `citation-verification` | Checks that every entry of a `.bib` file exists and that its title, author surnames and year match CrossRef, Europe PMC or OpenAlex, to catch fabricated or garbled references. |

Both tools check existence and reproducibility, not scientific correctness: a figure can be fully
provenanced and still wrong, and a real reference can still fail to support the sentence it is cited
for.

## What it looks like

`citation-verification` on a two-entry `.bib`, one real reference and one invented:

```text
$ python3 plugins/citation-verification/skills/citation-verification/scripts/verify_citations.py refs.bib
Parsed 2 entries from refs.bib

[1/2] ✔ gasparrini2015: ✔ exists; title/author/year agree (claim NOT checked)
[2/2] ✗ fake2024: ✗ no good match — possibly fabricated or badly garbled

— claim-support is NOT checked; ✔ means the paper exists & metadata agrees only —
```

`check_fig_prov.py` on a figures folder where one figure was edited after rendering and
another never got a sidecar:

```text
$ python3 plugins/figure-provenance/skills/figure-provenance/scripts/check_fig_prov.py figures/
  [OK       ] fig1_cohort.png: 3f9a1c2b7d
  [HARD_FAIL] fig2_curves.png: figure changed since provenance was recorded (hash mismatch)
  [HARD_FAIL] fig3_map.png: no .prov.json sidecar

2 hard-fail · 0 soft-flag · 3 figures
```

## Install

```
/plugin marketplace add EdsonAscencio/epi-skills
/plugin install figure-provenance@epi-skills
/plugin install citation-verification@epi-skills
```

The scripts also run on their own:

```bash
python3 plugins/figure-provenance/skills/figure-provenance/scripts/check_fig_prov.py figures/
python3 plugins/citation-verification/skills/citation-verification/scripts/verify_citations.py refs.bib --output report.md
```

`check_fig_prov.py` needs only the Python standard library; `verify_citations.py` needs `requests`.
Set `CITATION_VERIFY_EMAIL` to use the APIs' polite pool.

## Tests

```bash
pip install pytest requests
pytest -q tests
```

## Licence

MIT. See `NOTICE.md` for the third-party origin of `citation-verification`.
