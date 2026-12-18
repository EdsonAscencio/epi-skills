import importlib.util
import subprocess
import sys
from pathlib import Path

import pytest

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


class FakeResponse:
    def __init__(self, payload, status=200):
        self.payload, self.status_code = payload, status

    def json(self):
        if isinstance(self.payload, Exception):
            raise self.payload
        return self.payload


def test_polite_sleep_also_under_api_only(tmp_path, monkeypatch):
    f = tmp_path / "refs.bib"
    f.write_text(bib)
    sleeps = []
    monkeypatch.setattr(vc.time, "sleep", lambda s: sleeps.append(s))
    monkeypatch.setattr(vc, "lookup", lambda entry, email: None)
    monkeypatch.setattr(sys, "argv", ["verify_citations.py", str(f), "--api-only"])
    vc.main()
    assert len(sleeps) == 2
    sleeps.clear()
    monkeypatch.setattr(sys, "argv", ["verify_citations.py", str(f), "--format-only"])
    vc.main()
    assert sleeps == []


def test_europepmc_compound_surnames(monkeypatch):
    payload = {"resultList": {"result": [{
        "title": "A study.", "authorString": "de la Cruz J, Van der Berg AB, Smith J.",
        "pubYear": "2020", "journalTitle": "J"}]}}
    monkeypatch.setattr(vc.requests, "get", lambda *a, **k: FakeResponse(payload))
    hit = vc.europepmc_lookup("10.1/x", None, None, None)
    assert hit["authors"] == ["de la Cruz", "Van der Berg", "Smith"]
    entry = {"title": "A study", "author": "de la Cruz, Juan and Smith, John", "year": "2020"}
    assert vc.match_score(entry, hit) == 1.0


def test_europepmc_title_query_escapes_quotes(monkeypatch):
    seen = {}

    def fake_get(url, headers=None, timeout=None, params=None):
        seen.update(params)
        return FakeResponse({"resultList": {"result": []}})

    monkeypatch.setattr(vc.requests, "get", fake_get)
    vc.europepmc_lookup(None, None, 'The "real" effect', None)
    assert seen["query"] == 'TITLE:"The \\"real\\" effect"'


def test_crossref_malformed_record_falls_back(monkeypatch):
    for payload in (ValueError("bad json"), {"message": {"issued": {"date-parts": []}}},
                    {"message": {"author": [None]}}, {"message": None}):
        monkeypatch.setattr(vc.requests, "get", lambda *a, p=payload, **k: FakeResponse(p))
        assert vc.crossref_by_doi("10.1/x", None) is None


def test_quoted_field_respects_braces():
    entries = vc.parse_bib('@article{k, author = "M{\\"u}ller, Hans", title = "T", year = 2020}')
    assert entries[0]["author"] == 'M\\"uller, Hans'
    assert entries[0]["title"] == "T"


def test_author_split_is_case_insensitive():
    entry = {"title": "A study", "author": "Smith, Jane AND Roe, Jim", "year": "2020"}
    api = {"title": "A study", "authors": ["Jane Smith"], "year": 2020}
    assert vc.match_score(entry, api) == pytest.approx(0.85)
