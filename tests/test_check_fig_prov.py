import hashlib
import json
import subprocess
import sys
from pathlib import Path

import pytest

script = (Path(__file__).resolve().parents[1] / "plugins" / "figure-provenance" / "skills"
          / "figure-provenance" / "scripts" / "check_fig_prov.py")


def write_sidecar(fig, **overrides):
    record = {
        "prov_schema_version": "1.0.0",
        "created_utc": "2026-01-01T00:00:00Z",
        "figure": {"path": fig.name, "output_hash_algo": "sha256",
                   "output_hash": hashlib.sha256(fig.read_bytes()).hexdigest()},
        "code": {"script": "make_fig.R", "git": {"commit": "a" * 40, "dirty": False}},
        "environment": {"r_version": "R version 4.5.0"},
        "recipe": "Test figure",
    }
    record.update(overrides)
    Path(str(fig) + ".prov.json").write_text(json.dumps(record))


def run_gate(*args):
    return subprocess.run([sys.executable, str(script), *map(str, args)],
                          capture_output=True, text=True)


@pytest.fixture
def fig(tmp_path):
    f = tmp_path / "fig1.png"
    f.write_bytes(b"\x89PNG fake figure bytes")
    return f


def test_figure_with_valid_sidecar_passes(fig):
    write_sidecar(fig)
    assert run_gate(fig.parent).returncode == 0


def test_figure_without_sidecar_fails(fig):
    out = run_gate(fig.parent)
    assert out.returncode == 1
    assert "no .prov.json sidecar" in out.stdout


def test_figure_changed_after_sidecar_fails(fig):
    write_sidecar(fig)
    fig.write_bytes(b"\x89PNG edited afterwards")
    out = run_gate(fig.parent)
    assert out.returncode == 1
    assert "hash mismatch" in out.stdout


def test_missing_recipe_is_soft_unless_required(fig):
    write_sidecar(fig, recipe=None)
    assert run_gate(fig.parent).returncode == 0
    assert run_gate(fig.parent, "--require-recipe").returncode == 1
    assert run_gate(fig.parent, "--strict").returncode == 1


def test_dirty_tree_fails_with_require_clean(fig):
    write_sidecar(fig, code={"script": "x.R", "git": {"commit": "b" * 40, "dirty": True}})
    assert run_gate(fig.parent).returncode == 0
    assert run_gate(fig.parent, "--require-clean").returncode == 1


def test_manifest_output_is_written(fig, tmp_path):
    write_sidecar(fig)
    manifest = tmp_path / "manifest.json"
    assert run_gate(fig.parent, "--output", manifest).returncode == 0
    assert manifest.exists()
