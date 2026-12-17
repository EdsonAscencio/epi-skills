import importlib.util
import subprocess
import sys
from pathlib import Path

script = (Path(__file__).resolve().parents[1] / "plugins" / "citation-verification" / "skills"
          / "citation-verification" / "scripts" / "verify_citations.py")
spec = importlib.util.spec_from_file_location("verify_citations", script)
vc = importlib.util.module_from_spec(spec)
spec.loader.exec_module(vc)

bib = """
@article{good2020,
  author = {Smith, Jane and Doe, John},
  title = {{A study of things}},
  journal = {Journal of Things},
  year = {2020},
  doi = {10.1000/xyz123}
}
@article{incomplete,
  title = {Missing fields here},
  year = {2021}
}
"""


def test_parse_bib_reads_entries_and_fields():
    entries = vc.parse_bib(bib)
    assert [e["_key"] for e in entries] == ["good2020", "incomplete"]
    assert entries[0]["_type"] == "article"
    assert entries[0]["doi"] == "10.1000/xyz123"


def test_format_errors_flags_missing_required_fields():
    good, bad = vc.parse_bib(bib)
    assert vc.format_errors(good) == []
    assert vc.format_errors(bad)


def test_doi_normalisation_strips_prefixes():
    assert vc._norm_doi("https://doi.org/10.1000/xyz123") == "10.1000/xyz123"
    assert vc._norm_doi("http://dx.doi.org/10.1000/xyz123") == "10.1000/xyz123"


def test_headers_are_anonymous_without_email():
    assert "mailto" not in vc._headers(None)["User-Agent"]
    assert "mailto:a@b.org" in vc._headers("a@b.org")["User-Agent"]


def test_verdict_thresholds():
    assert vc.verdict(0.95)[0] == "metadata_verified"
    assert vc.verdict(0.80)[0] == "partial"
    assert vc.verdict(0.10)[0] == "mismatch"


def test_format_only_run_needs_no_network(tmp_path):
    f = tmp_path / "refs.bib"
    f.write_text(bib)
    out = subprocess.run([sys.executable, str(script), str(f), "--format-only"],
                         capture_output=True, text=True)
    assert "Parsed 2 entries" in out.stdout
