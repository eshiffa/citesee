import csv
import sys
from pathlib import Path

import pytest

SRC = Path(__file__).resolve().parents[1] / "src" / "citesee"
sys.path.insert(0, str(SRC))

import main as citesee  # noqa: E402


class FakeResponse:
    def __init__(self, status_code, payload=None, raise_json=False):
        self.status_code = status_code
        self._payload = payload
        self._raise_json = raise_json

    def json(self):
        if self._raise_json:
            raise ValueError("bad json")
        return self._payload


# --- extract_doi ---

def test_extract_doi_basic():
    assert citesee.extract_doi("Smith 2020 doi:10.1000/ABC.123.") == "10.1000/abc.123"


def test_extract_doi_strips_trailing_paren():
    assert citesee.extract_doi("(see 10.1000/abc)") == "10.1000/abc"


def test_extract_doi_first_only():
    assert citesee.extract_doi("10.1111/aaa and 10.2222/bbb") == "10.1111/aaa"


def test_extract_doi_none():
    assert citesee.extract_doi("no doi here") is None


def test_extract_doi_from_url_prefix():
    assert citesee.extract_doi("https://doi.org/10.1234/xyz") == "10.1234/xyz"


# --- clean_citation ---

def test_clean_citation_removes_number_only_lines():
    assert citesee.clean_citation("First line\n42\nSecond line") == "First line Second line"


def test_clean_citation_collapses_whitespace():
    assert citesee.clean_citation("a   b\t c") == "a b c"


def test_clean_citation_preserves_word_spacing():
    assert citesee.clean_citation("Dark energy with supernova") == "Dark energy with supernova"


# --- evaluate_year_signal ---

def test_year_signal_ignores_digits_inside_doi():
    cit = "Smith 2010, ApJ, doi:10.1088/0004-637x/724/1/511"
    res = citesee.evaluate_year_signal(cit, 2010)
    assert res["passed"] and not res["skipped"]


def test_year_signal_doi_only_is_skipped():
    cit = "doi:10.1088/0004-637x/724/1/511"
    res = citesee.evaluate_year_signal(cit, 2010)
    assert res["skipped"] and res["passed"]


def test_year_signal_pass_within_one_year():
    assert citesee.evaluate_year_signal("Published 2011", 2010)["passed"]


def test_year_signal_fail():
    res = citesee.evaluate_year_signal("Published 1999", 2013)
    assert not res["passed"]
    assert res["note"] == "Year mismatch (citation=1999 record=2013)"


def test_year_signal_skip_when_api_year_none():
    res = citesee.evaluate_year_signal("2010", None)
    assert res["skipped"] and res["passed"]


# --- partial_ratio ---

def test_partial_ratio_identical():
    assert citesee.partial_ratio("dark energy", "dark energy") == 1.0


def test_partial_ratio_title_inside_citation():
    r = citesee.partial_ratio("dark energy", "a study of dark energy in the universe")
    assert r == pytest.approx(1.0)


def test_partial_ratio_unrelated():
    assert citesee.partial_ratio("zzzzzz", "qqqqqq") == 0.0


def test_partial_ratio_empty():
    assert citesee.partial_ratio("", "abc") == 0.0


# --- title / year signals ---

def test_title_signal_first60_verbatim():
    api = "Dark Energy and the Accelerating Universe"
    cit = "Smith 1999 Dark Energy and the Accelerating Universe ApJ 117 707"
    res = citesee.evaluate_title_signal(cit, api)
    assert res["passed"] and not res["skipped"]


def test_title_signal_ratio_pass():
    api = "A Study of Dark Energy in Modern Cosmology"
    cit = "X Study of Dark Energy in Modern Cosmology"
    res = citesee.evaluate_title_signal(cit, api)
    assert res["passed"]


def test_title_signal_fail_records_note():
    res = citesee.evaluate_title_signal("Completely unrelated citation text", "Quantum field theory of everything")
    assert not res["passed"]
    assert res["note"].startswith("Title mismatch (ratio=")


def test_title_signal_skipped_when_no_api_title():
    res = citesee.evaluate_title_signal("anything", None)
    assert res["skipped"] and res["passed"]


# --- classify ---

def test_classify_not_found():
    status, note = citesee.classify({"status": "not_found", "title": None, "year": None, "note": ""}, "x")
    assert status == "Not Found"
    assert note == "not indexed in Crossref"


def test_classify_error():
    status, note = citesee.classify({"status": "error", "title": None, "year": None, "note": "Crossref HTTP 503"}, "x")
    assert status == "Error" and note == "Crossref HTTP 503"


def test_classify_verified():
    api = {"status": "record", "title": "Dark Energy and the Accelerating Universe", "year": 1999, "note": ""}
    cit = "Smith 1999 Dark Energy and the Accelerating Universe ApJ"
    assert citesee.classify(api, cit) == ("Verified", "")


def test_classify_flagged_year_only():
    api = {"status": "record", "title": "Dark Energy and the Accelerating Universe", "year": 1999, "note": ""}
    cit = "Smith 2015 Dark Energy and the Accelerating Universe ApJ"
    status, note = citesee.classify(api, cit)
    assert status == "Flagged"
    assert "Year mismatch" in note


def test_classify_flagged_both_signals():
    api = {"status": "record", "title": "Quantum Field Theory", "year": 1999, "note": ""}
    cit = "Completely unrelated citation 2015"
    status, note = citesee.classify(api, cit)
    assert status == "Flagged"
    assert "Title mismatch" in note and "Year mismatch" in note and "; " in note


# --- sanitize_csv_cell ---

@pytest.mark.parametrize("value,expected", [
    ("=SUM(A1)", "'=SUM(A1)"),
    ("+1", "'+1"),
    ("-5", "'-5"),
    ("@cmd", "'@cmd"),
    ("normal", "normal"),
    ("", ""),
    (None, ""),
])
def test_sanitize_csv_cell(value, expected):
    assert citesee.sanitize_csv_cell(value) == expected


# --- write_csv_report / write_fatal_csv ---

def test_write_csv_report_layout(tmp_path):
    out = tmp_path / "report.csv"
    unique_dois = {
        "10.1111/abc": {
            "citation": "Smith 1999, Dark Energy and the Accelerating Universe",
            "duplicate_count": 2,
            "status": "Verified",
            "note": "",
            "api_result": {
                "status": "record",
                "title": "Dark Energy and the Accelerating Universe",
                "year": 1999,
                "note": "",
            },
        }
    }
    unsupported = ["Smith no doi citation"]
    summary = {
        "citations_found": 3, "unique_dois": 1, "unsupported": 1,
        "verified": 1, "flagged": 0, "not_found": 0, "errors": 0,
    }
    citesee.write_csv_report(out, unique_dois, unsupported, summary)

    rows = list(csv.reader(out.read_text(encoding="utf-8").splitlines()))
    assert rows[0] == citesee.CSV_HEADER
    assert rows[1][1] == "10.1111/abc"
    assert rows[1][2] == "Verified"
    assert rows[1][4] == "2"
    assert rows[2][2] == "Unsupported"
    assert rows[2][3] == "no DOI in citation"
    assert rows[3] == [""] * 7

    summary_rows = rows[4:]
    assert len(summary_rows) == 7
    expected_metrics = [
        "citations_found", "unique_dois", "unsupported",
        "verified", "flagged", "not_found", "errors",
    ]
    assert [r[1] for r in summary_rows] == expected_metrics
    for r in summary_rows:
        assert r[0] == "#SUMMARY"
        assert r[2] == ""
    assert summary_rows[0][3] == "3"
    assert summary_rows[3][3] == "1"


def test_write_csv_report_escapes_formula_cells(tmp_path):
    out = tmp_path / "report.csv"
    summary = {k: 0 for k in [
        "citations_found", "unique_dois", "unsupported",
        "verified", "flagged", "not_found", "errors",
    ]}
    citesee.write_csv_report(out, {}, ["=SUM(A1)"], summary)
    rows = list(csv.reader(out.read_text(encoding="utf-8").splitlines()))
    assert rows[1][0] == "'=SUM(A1)"


def test_write_fatal_csv(tmp_path):
    out = tmp_path / "fatal.csv"
    citesee.write_fatal_csv(out)
    rows = list(csv.reader(out.read_text(encoding="utf-8").splitlines()))
    assert len(rows) == 8
    for r in rows:
        assert len(r) == 7
        assert r[0] == "#SUMMARY"
        assert r[2] == ""
    assert rows[0][1] == "citations_found" and rows[0][3] == "0"
    assert rows[-1][1] == "error_extraction" and rows[-1][3] == "1"


def test_fatal_exit_writes_csv_and_exits(tmp_path, capsys):
    out = tmp_path / "fatal.csv"
    with pytest.raises(SystemExit) as exc:
        citesee.fatal_exit("Fatal error: no references", out)
    assert exc.value.code == 1
    captured = capsys.readouterr().out
    assert "Fatal error: no references" in captured
    assert "Citations found: 0" in captured
    assert out.exists()


# --- query_crossref (mocked requests.get; no real network) ---

def _no_sleep(monkeypatch):
    monkeypatch.setattr(citesee.time, "sleep", lambda _s: None)


def test_query_crossref_200_record(monkeypatch):
    _no_sleep(monkeypatch)
    calls = []

    def fake_get(url, timeout):
        calls.append(url)
        return FakeResponse(200, {"message": {"title": ["Some Title"], "issued": {"date-parts": [[2020]]}}})

    monkeypatch.setattr(citesee.requests, "get", fake_get)
    res = citesee.query_crossref("10.1000/abc")
    assert res == {"status": "record", "title": "Some Title", "year": 2020, "note": ""}
    assert len(calls) == 1
    assert "%2F" in calls[0]
    assert "mailto=" in calls[0]


def test_query_crossref_404(monkeypatch):
    _no_sleep(monkeypatch)
    monkeypatch.setattr(citesee.requests, "get", lambda url, timeout: FakeResponse(404))
    res = citesee.query_crossref("10.1000/missing")
    assert res["status"] == "not_found"
    assert res["note"] == "not indexed in Crossref"


def test_query_crossref_429_retry_success(monkeypatch):
    _no_sleep(monkeypatch)
    responses = [
        FakeResponse(429),
        FakeResponse(200, {"message": {"title": ["T"], "issued": {"date-parts": [[2021]]}}}),
    ]
    calls = {"n": 0}

    def fake_get(url, timeout):
        calls["n"] += 1
        return responses[calls["n"] - 1]

    monkeypatch.setattr(citesee.requests, "get", fake_get)
    res = citesee.query_crossref("10.1000/abc")
    assert res["status"] == "record"
    assert calls["n"] == 2


def test_query_crossref_429_twice_error(monkeypatch):
    _no_sleep(monkeypatch)
    monkeypatch.setattr(citesee.requests, "get", lambda url, timeout: FakeResponse(429))
    res = citesee.query_crossref("10.1000/abc")
    assert res["status"] == "error"
    assert res["note"] == "Crossref HTTP 429"


def test_query_crossref_500_twice_error(monkeypatch):
    _no_sleep(monkeypatch)
    monkeypatch.setattr(citesee.requests, "get", lambda url, timeout: FakeResponse(500))
    res = citesee.query_crossref("10.1000/abc")
    assert res["status"] == "error"
    assert res["note"] == "Crossref HTTP 500"


def test_query_crossref_timeout(monkeypatch):
    _no_sleep(monkeypatch)

    def fake_get(url, timeout):
        raise citesee.requests.exceptions.Timeout("timed out")

    monkeypatch.setattr(citesee.requests, "get", fake_get)
    res = citesee.query_crossref("10.1000/abc")
    assert res["status"] == "error"
    assert res["note"].startswith("Request failed")


def test_query_crossref_malformed_200(monkeypatch):
    _no_sleep(monkeypatch)
    monkeypatch.setattr(citesee.requests, "get", lambda url, timeout: FakeResponse(200, raise_json=True))
    res = citesee.query_crossref("10.1000/abc")
    assert res["status"] == "error"
    assert res["note"] == "Malformed response"


# --- misc helpers ---

def test_strip_html_xml_removes_tag_contents():
    out = citesee.strip_html_xml("Title <i>italic</i> end")
    assert "italic" not in out
    assert "Title" in out


def test_clean_title_text():
    assert citesee.clean_title_text("Hello, World!") == "hello world"