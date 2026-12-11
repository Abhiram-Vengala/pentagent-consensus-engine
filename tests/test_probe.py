"""The probe must survive anything the portal does. Responses here are made up; no network."""
import importlib.util
import json
import zipfile
from pathlib import Path

import httpx

SPEC = importlib.util.spec_from_file_location(
    "probe_sedia", Path(__file__).resolve().parents[1] / "tools" / "probe_sedia.py")
probe = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(probe)


def run(tmp_path, handler):
    with httpx.Client(transport=httpx.MockTransport(handler), follow_redirects=True) as client:
        p = probe.Probe(client, tmp_path)
        archive = p.run()
    return p, "\n".join(p.lines), zipfile.ZipFile(archive).namelist()


def test_records_fields_links_and_downloads(tmp_path):
    form = "https://ec.europa.eu/x/temp-form/af/made_up.pdf"
    record = {"metadata": {"identifier": [probe.TOPIC], "callIdentifier": [probe.CALL],
                           "budgetOverview": [json.dumps({"made": {"up": 1}})],
                           "topicConditions": [f'<a href="{form}">form</a>'
                                               '<a href="https://example.com/evil.pdf">x</a>']}}

    def handler(request):
        if request.url.host == "api.tech.ec.europa.eu":
            return httpx.Response(200, json={"totalResults": 1, "results": [record]})
        if str(request.url) == form:
            return httpx.Response(200, content=b"%PDF-1.7 made up")
        return httpx.Response(404, text="no")

    p, report, names = run(tmp_path, handler)
    assert "result.metadata.budgetOverview[](json).made.up = 1" in report
    assert "destination: NOT FOUND" in report
    assert "data/sources/raw/made_up.pdf" in names
    assert "skipped, not an https europa.eu address: https://example.com/evil.pdf" in report


def test_everything_unreachable_still_produces_a_report(tmp_path):
    def handler(request):
        raise httpx.ConnectError("offline", request=request)

    _, report, names = run(tmp_path, handler)
    assert "UNREACHABLE" in report and "data/opportunities/raw/report.txt" in names


def test_unexpected_shapes_do_not_crash(tmp_path):
    _, report, _ = run(tmp_path, lambda request: httpx.Response(200, text="<html>maintenance</html>"))
    assert "not the expected shape" in report and "NOT a document" in report


def test_redirect_off_europa_is_not_saved(tmp_path):
    def handler(request):
        if request.url.host == "evil.example":
            return httpx.Response(200, content=b"%PDF nope")
        return httpx.Response(302, headers={"location": "https://evil.example/a.pdf"})

    _, _, names = run(tmp_path, handler)
    assert not any(n.startswith("data/sources/") for n in names)
