# epi-skills

Claude Code plugins for research integrity in epidemiology and other quantitative research.

| Plugin | What it does |
|---|---|
| `figure-provenance` | Writes a `.prov.json` sidecar next to each figure (commit, environment, seed, inputs, recipe) and provides a gate that fails a build when a figure has no sidecar or changed after it was recorded. |
| `citation-verification` | Checks that every entry of a `.bib` file exists and that its title, first author and year match CrossRef, Europe PMC or OpenAlex, to catch fabricated or garbled references. |

Both tools check existence and reproducibility, not scientific correctness: a figure can be fully
provenanced and still wrong, and a real reference can still fail to support the sentence it is cited
for.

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
