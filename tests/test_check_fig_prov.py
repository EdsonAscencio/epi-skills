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


@pytest.mark.parametrize("overrides", [
    {"figure": None},
    {"code": None},
    {"code": {"script": "x.R", "git": None}},
    {"figure": "fig1.png"},
])
def test_null_or_wrong_type_fields_hard_fail(fig, overrides):
    write_sidecar(fig, **overrides)
    out = run_gate(fig.parent)
    assert out.returncode == 1
    assert "HARD_FAIL" in out.stdout
    assert "Traceback" not in out.stderr


def test_non_object_root_hard_fails(fig):
    Path(str(fig) + ".prov.json").write_text("[1, 2, 3]")
    out = run_gate(fig.parent)
    assert out.returncode == 1
    assert "not a JSON object" in out.stdout
    assert "Traceback" not in out.stderr


def test_soft_flags_do_not_hide_required_recipe(fig):
    write_sidecar(fig, recipe=None,
                  code={"script": "x.R", "git": {"commit": "b" * 40, "dirty": True}})
    out = run_gate(fig.parent, "--require-recipe")
    assert out.returncode == 1
    assert "dirty working tree" in out.stdout
    assert "no plain-language recipe" in out.stdout
    write_sidecar(fig, recipe=None, code={"script": "x.R", "git": {"commit": None}})
    out = run_gate(fig.parent, "--require-recipe")
    assert out.returncode == 1
    assert "no git commit recorded" in out.stdout


def test_single_figure_path_is_checked(fig):
    out = run_gate(fig)
    assert out.returncode == 1
    assert "no .prov.json sidecar" in out.stdout
    write_sidecar(fig)
    out = run_gate(fig)
    assert out.returncode == 0
    assert "1 figures" in out.stdout


def test_empty_directory_exits_zero_with_message(tmp_path):
    out = run_gate(tmp_path)
    assert out.returncode == 0
    assert "no figures found" in out.stdout


r_script = script.parent / "save_fig_with_prov.R"


def _r_ready():
    import shutil
    if not shutil.which("Rscript"):
        return False
    probe = subprocess.run(["Rscript", "-e", "quit(status = !requireNamespace('jsonlite'))"],
                           capture_output=True)
    return probe.returncode == 0


@pytest.mark.skipif(not _r_ready(), reason="Rscript with jsonlite not available")
def test_r_sidecar_time_is_utc_and_dirty_is_na_outside_repo(tmp_path):
    figure = tmp_path / "fig.png"
    figure.write_bytes(b"png")
    code = (f'source("{r_script}"); Sys.setenv(TZ = "America/Lima"); '
            f'invisible(fig_prov_record("{figure}", recipe = "r test"))')
    out = subprocess.run(["Rscript", "-e", code], capture_output=True, text=True, cwd=tmp_path)
    assert out.returncode == 0, out.stderr
    rec = json.loads(Path(str(figure) + ".prov.json").read_text())
    assert rec["code"]["git"]["dirty"] is None
    stamp = rec["created_utc"]
    import datetime as dt
    recorded = dt.datetime.strptime(stamp, "%Y-%m-%dT%H:%M:%SZ").replace(tzinfo=dt.timezone.utc)
    assert abs((dt.datetime.now(dt.timezone.utc) - recorded).total_seconds()) < 300
