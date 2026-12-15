"""Resolving, storing and browsing opportunities. Synthetic documents; no network."""
from __future__ import annotations

import casi_fixtures as fx
from casi_helpers import app

URL = ("https://ec.europa.eu/info/funding-tenders/opportunities/portal/screen/opportunities/topic-details/"
       f"{fx.TOPIC}?order=DESC&pageNumber=1&sortBy=startDate&keywords=quantum")


def test_topic_id_url_and_call_id_lead_to_the_same_record(tmp_path):
    with app(tmp_path) as client:
        by_id = client.post("/api/resolve", json={"input": f"  {fx.TOPIC.lower()} "}).json()
        by_url = client.post("/api/resolve", json={"input": URL}).json()
        by_call = client.post("/api/resolve", json={"input": fx.CALL}).json()
        assert by_id["kind"] == by_url["kind"] == "topic" and by_call["kind"] == "call"
        record = by_id["opportunity"]
        assert record["topic_id"] == by_url["opportunity"]["topic_id"] == fx.TOPIC
        assert fx.TOPIC in [t["topic_id"] for t in by_call["topics"]] and len(by_call["topics"]) == 2
        assert (record["call_id"], record["action_type"], record["deadlines"]) == (fx.CALL, "RIA", ["2026-09-15"])
        assert record["destination"] == "" and "No destination" in record["destination_note"]
        assert record["lump_sum"] and record["source_sha256"] and record["source_pages"] == [1]
        assert any("portal search service did not answer" in n for n in by_id["notes"])


def test_unknown_identifier_and_unreachable_source_are_reported(tmp_path):
    with app(tmp_path) as client:
        response = client.post("/api/resolve", json={"input": "HORIZON-CL3-2026-99-NOPE-07"})
        assert response.status_code == 502 and response.json()["error"]["code"] == "unreachable"
        assert client.post("/api/resolve", json={"input": "hello"}).json()["error"]["code"] == "not_found"


def test_offline_mode_uses_the_stored_record_and_never_calls_out(tmp_path):
    with app(tmp_path) as client:
        client.post("/api/resolve", json={"input": fx.TOPIC})
    seen: list = []
    with app(tmp_path, offline=True, transport=fx.transport(seen=seen)) as client:
        found = client.post("/api/resolve", json={"input": fx.TOPIC}).json()
        assert found["opportunity"]["topic_id"] == fx.TOPIC and not seen
        missing = client.post("/api/resolve", json={"input": "HORIZON-CL4-2026-01-X-01"})
        assert missing.status_code == 502 and "Offline" in missing.json()["error"]["message"]


def test_browse_load_filter_and_snapshot(tmp_path):
    with app(tmp_path) as client:
        assert client.get("/api/opportunities").json()["total"] == 0
        loaded = client.post("/api/opportunities/refresh",
                             json={"work_programme": "HORIZON-CL3", "period": "2026-2027"})
        assert loaded.json() == {"topics": 2}
        facets = client.get("/api/opportunities/facets").json()
        assert facets["calls"] == [fx.CALL] and facets["action_types"] == ["RIA"]
        assert client.get("/api/opportunities", params={"q": "secure software"}).json()["total"] == 1
        assert client.get(f"/api/opportunities/{fx.TOPIC}").json()["title"].startswith("SYNTHETIC")
        assert client.get("/api/opportunities/HORIZON-CL3-2026-NONE-01").status_code == 404
        bad = client.post("/api/opportunities/refresh", json={"work_programme": "X", "period": "2026-2027"})
        assert bad.status_code == 400
    (tmp_path / "casi.db").unlink()  # the snapshot files alone still list the topics
    with app(tmp_path, offline=True) as client:
        items = client.get("/api/opportunities").json()
        assert items["total"] == 2
        assert "snapshot" in client.get(f"/api/opportunities/{fx.TOPIC}").json()["source"]


def test_only_official_https_addresses_are_fetched():
    from api.net import Fetcher, SourceError, official
    assert official("https://ec.europa.eu/a.pdf")
    for url in ("http://ec.europa.eu/a", "https://europa.eu.evil.test/a", "https://evil.test/europa.eu"):
        assert not official(url)
    redirect = fx.httpx.MockTransport(
        lambda r: fx.httpx.Response(302, headers={"location": "https://evil.test/x.pdf"}))
    try:
        Fetcher(transport=redirect).get("https://ec.europa.eu/a.pdf")
    except SourceError as exc:
        assert exc.code == "not_allowed"
    else:
        raise AssertionError("a redirect off europa.eu was followed")


def test_work_programme_can_be_uploaded_when_nothing_can_be_fetched(tmp_path):
    with app(tmp_path, offline=True) as client:
        assert client.post("/api/resolve", json={"input": URL}).status_code == 502
        uploaded = client.post("/api/sources/upload", data={"kind": "work_programme", "topic_id": URL},
                               files={"file": ("wp.pdf", fx.work_programme())})
        assert uploaded.status_code == 201, uploaded.text
        found = client.post("/api/resolve", json={"input": URL}).json()
        assert found["opportunity"]["topic_id"] == fx.TOPIC
        assert "uploaded by you" in found["opportunity"]["source"] and not found["opportunity"]["source_url"]
        bad = client.post("/api/sources/upload", data={"kind": "work_programme", "topic_id": "nonsense"},
                          files={"file": ("wp.pdf", fx.work_programme())})
        assert bad.status_code == 400
