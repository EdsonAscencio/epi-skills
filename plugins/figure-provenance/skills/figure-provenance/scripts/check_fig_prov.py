#!/usr/bin/env python3
"""check_fig_prov.py — gate: every figure in a directory (or a single figure file) must carry
a resolvable .prov.json.

Binds each figure to the code + environment + reasoning that produced it, and refuses to ship
a figure whose provenance is missing, malformed, or STALE (the recorded hash no longer matches
the file on disk).

Unknown or borderline cases -> SOFT_FLAG (warning); genuine defects -> HARD_FAIL.
--strict promotes soft flags to failures.

Exit 0 = all figures provenanced and consistent, or no figures found (a message says so).
Exit 1 = at least one HARD_FAIL (or, under --strict, at least one SOFT_FLAG).

Stdlib only.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import sys
from pathlib import Path

FIG_EXTS = {".png", ".pdf", ".svg", ".jpg", ".jpeg", ".tif", ".tiff", ".eps"}
REQUIRED = ["prov_schema_version", "created_utc", "figure", "code", "environment"]


def digest(path: Path, algo: str) -> str | None:
    if algo not in ("sha256", "md5"):
        return None
    h = hashlib.new(algo)
    with open(path, "rb") as f:
        for chunk in iter(lambda: f.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def check_one(fig: Path, require_recipe: bool, require_clean: bool):
    """Return (verdict, message). verdict in {'OK','SOFT_FLAG','HARD_FAIL'}.

    Every issue found is reported; the verdict is the worst of them.
    """
    side = Path(str(fig) + ".prov.json")
    if not side.exists():
        return "HARD_FAIL", "no .prov.json sidecar"
    try:
        rec = json.loads(side.read_text())
    except Exception as e:  # noqa: BLE001
        return "HARD_FAIL", f"sidecar not valid JSON ({e})"
    if not isinstance(rec, dict):
        return "HARD_FAIL", "sidecar root is not a JSON object"

    missing = [k for k in REQUIRED if k not in rec]
    if missing:
        return "HARD_FAIL", f"sidecar missing keys: {', '.join(missing)}"
    for key in ("figure", "code"):
        if not isinstance(rec[key], dict):
            return "HARD_FAIL", f"sidecar field '{key}' is not an object"
    git = rec["code"].get("git", {})
    if not isinstance(git, dict):
        return "HARD_FAIL", "sidecar field 'code.git' is not an object"

    issues = []
    algo = rec["figure"].get("output_hash_algo")
    recorded = rec["figure"].get("output_hash")
    if not recorded or not algo:
        issues.append(("HARD_FAIL", "sidecar records no output hash"))
    else:
        now = digest(fig, algo)
        if now is None:
            issues.append(("SOFT_FLAG", f"cannot recompute {algo} hash to verify"))
        elif now != recorded:
            issues.append(("HARD_FAIL",
                           "figure changed since provenance was recorded (hash mismatch)"))

    commit = git.get("commit")
    if not commit or commit == "null":
        issues.append(("SOFT_FLAG", "no git commit recorded"))

    if git.get("dirty") is True:
        issues.append(("HARD_FAIL" if require_clean else "SOFT_FLAG",
                       "rendered from a dirty working tree"))

    recipe = rec.get("recipe")
    if not recipe or recipe == "null":
        issues.append(("HARD_FAIL" if require_recipe else "SOFT_FLAG",
                       "no plain-language recipe"))

    if not issues:
        return "OK", str(commit)[:10]
    worst = "HARD_FAIL" if any(v == "HARD_FAIL" for v, _ in issues) else "SOFT_FLAG"
    return worst, "; ".join(msg for _, msg in issues)


def main() -> None:
    ap = argparse.ArgumentParser(description="Figure-provenance gate")
    ap.add_argument("figures_dir", type=Path,
                    help="directory of figures to gate, or a single figure file")
    ap.add_argument("--require-recipe", action="store_true", help="missing recipe -> HARD_FAIL")
    ap.add_argument("--require-clean", action="store_true", help="dirty working tree -> HARD_FAIL")
    ap.add_argument("--strict", action="store_true", help="promote SOFT_FLAG to failure")
    ap.add_argument("--output", type=Path, default=None, help="write a figures manifest json here")
    args = ap.parse_args()

    if not args.figures_dir.exists():
        print(f"figures dir not found: {args.figures_dir}", file=sys.stderr)
        sys.exit(2)

    if args.figures_dir.is_file():
        figs = [args.figures_dir]
    else:
        figs = sorted(
            p for p in args.figures_dir.rglob("*")
            if p.suffix.lower() in FIG_EXTS and not p.name.endswith(".prov.json")
        )
    if not figs:
        print(f"no figures found under {args.figures_dir}")
        sys.exit(0)

    rows, hard, soft = [], 0, 0
    for fig in figs:
        verdict, msg = check_one(fig, args.require_recipe, args.require_clean)
        hard += verdict == "HARD_FAIL"
        soft += verdict == "SOFT_FLAG"
        rows.append({"figure": str(fig), "verdict": verdict, "message": msg})
        print(f"  [{verdict:9}] {fig.name}: {msg}")

    print(f"\n{hard} hard-fail · {soft} soft-flag · {len(figs)} figures")

    if args.output:
        args.output.write_text(json.dumps({"figures": rows}, indent=2))
        print(f"manifest -> {args.output}")

    sys.exit(1 if (hard or (args.strict and soft)) else 0)


if __name__ == "__main__":
    main()
