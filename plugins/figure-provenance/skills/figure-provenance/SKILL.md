---
name: figure-provenance
description: "Bind each figure to the code, environment and reasoning that made it through a .prov.json sidecar, and gate a build so no figure ships without one. Use when asked to make figures auditable or reproducible, to add provenance to figures, to answer a data-integrity query about a figure, or before submitting a manuscript. Does NOT verify scientific correctness."
---

# Figure provenance

A figure in a paper is usually the end of a long chain: a script, a commit, a set of package
versions, a random seed and some input files. This skill writes that chain next to the figure as a
small JSON sidecar (`<figure>.prov.json`) and provides a gate that fails a build when a figure has
no sidecar, or when the figure changed after its sidecar was written.

## What it records and what it does not check

| Records | Does not check |
|---|---|
| Git commit, branch and whether the working tree was dirty at render time | That the analysis is methodologically correct |
| R version, platform, package versions, `renv.lock` hash, RNG seed | That the figure supports the claim in its caption |
| Script path, input-file hashes, a one-sentence recipe, a pointer to the reasoning | That the inputs were the right inputs |

A passing gate means "this figure is reproducible and its provenance is intact", never "this
figure is right".

## Components

- `scripts/check_fig_prov.py`: the gate (Python standard library only). Every figure file in a
  directory (`.png .pdf .svg .jpg .jpeg .tif .tiff .eps`) must have a readable `.prov.json` whose
  recorded SHA-256 still matches the file. Exit code 1 on any hard failure.
- `scripts/save_fig_with_prov.R`: a reference R implementation of the sidecar
  (`save_fig_with_prov()` wraps `ggplot2::ggsave()`; `fig_prov_record()` writes a sidecar for any
  existing file). It needs `jsonlite` and `digest`.

## Writing the sidecar in R

Either source `save_fig_with_prov.R`, or write the block out at each save site:

```r
ggsave("output/figures/fig_curves.png", fig_curves,
       width = 170, height = 100, units = "mm", dpi = 600, bg = "white")
jsonlite::write_json(
  list(
    prov_schema_version = "1.0.0",
    created_utc = format(Sys.time(), "%Y-%m-%dT%H:%M:%SZ", tz = "UTC"),
    figure = list(
      path = "output/figures/fig_curves.png",
      output_hash_algo = "sha256",
      output_hash = digest::digest(file = "output/figures/fig_curves.png", algo = "sha256"),
      bytes = file.size("output/figures/fig_curves.png")
    ),
    code = list(
      script = "R/06_main_figure.R",
      git = list(
        commit = system2("git", c("rev-parse", "HEAD"), stdout = TRUE),
        branch = system2("git", c("rev-parse", "--abbrev-ref", "HEAD"), stdout = TRUE),
        dirty = length(system2("git", c("status", "--porcelain"), stdout = TRUE)) > 0
      )
    ),
    environment = list(
      r_version = R.version.string,
      platform = R.version$platform,
      rng = list(seed = 2026, kind = RNGkind()[[1]]),
      packages = as.list(vapply(sessionInfo()$otherPkgs, function(p) p$Version, ""))
    ),
    recipe = "Pooled exposure-response curve, lag 0-10, all cities",
    reasoning_pointer = "docs/decisions/lag-choice.md",
    inputs = list(
      list(path = "data/panel.rds", hash_algo = "sha256",
           hash = digest::digest(file = "data/panel.rds", algo = "sha256"))
    )
  ),
  "output/figures/fig_curves.png.prov.json",
  auto_unbox = TRUE, pretty = TRUE, null = "null", na = "null"
)
```

Leave out a field the project cannot fill instead of writing a placeholder (no `git` outside a
repository, no `rng` without a stochastic step, no `inputs` when nothing is read from disk).
`recipe` is never empty.

## Running the gate

```bash
python3 scripts/check_fig_prov.py figures/
python3 scripts/check_fig_prov.py figures/ --require-recipe --require-clean --strict
python3 scripts/check_fig_prov.py figures/ --output figures_manifest.json
python3 scripts/check_fig_prov.py figures/fig_curves.png   # one figure
```

The argument is a directory (searched recursively) or a single figure file. A directory with no
figure files prints "no figures found" and exits 0.

`--require-recipe` turns a missing recipe into a hard failure, `--require-clean` does the same for a
figure rendered from a dirty working tree, and `--strict` makes soft flags fail too. Every issue of a
figure is listed, and its verdict is the worst of them.

## Workflow when invoked

1. Find the figures directory (or the single figure) to cover.
2. Add the sidecar block under each figure save in the pipeline, with at least a recipe. If the
   render cannot be re-run cheaply, write the block without the `ggsave()` call for each existing
   file.
3. Point `reasoning_pointer` at a note that explains the analytic choices behind the figure.
4. Run `check_fig_prov.py` before circulating. Treat every hard failure as blocking and review the
   soft flags.
5. Tell the user that this proves reproducibility, not correctness.

## Honesty rules

- Never hand-write or back-date a `.prov.json` to make the gate pass; regenerate it from a real
  render. A figure whose provenance cannot be reproduced stays flagged.
- A figure rendered from a dirty working tree is reproducible only once that tree is committed.
