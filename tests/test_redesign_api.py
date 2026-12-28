"""The two endpoints of the redesigned screens: ID detection from a file, and a run's main concerns."""
from __future__ import annotations

import io

from docx import Document

import casi_fixtures as fx
from casi_helpers import app, application, finish, upload

from api.documents import topic_ids

OTHER = "HORIZON-CL3-2026-01"


def docx(*paragraphs: str, header: str = "") -> bytes:
    document = Document()
    if header:
        document.sections[0].header.paragraphs[0].text = header
    for text in paragraphs:
        document.add_paragraph(text)
    out = io.BytesIO()
    document.save(out)
    return out.getvalue()


def ids(data: bytes, kind: str = "docx") -> list[str]:
    return [c["identifier"] for c in topic_ids.find(data, kind)]


def test_finds_ids_in_body_header_and_broken_lines():
    assert ids(docx(f"Topic: {fx.TOPIC}")) == [fx.TOPIC]
    assert ids(docx("Nothing here.", header=f"Part B {fx.TOPIC}")) == [fx.TOPIC]
    assert ids(docx("Topic HORIZON-CL3-2026-02-CS- ECCC-01.")) == [fx.TOPIC]
    assert ids(docx("horizon europe HORIZON-CL… and HORIZON-RIA are not IDs.")) == []
    assert ids(f"see {fx.TOPIC.replace('-', '–')}".encode(), "txt") == [fx.TOPIC]


def test_ranks_the_specific_id_near_the_start_first():
    later = "word " * 1200
    found = topic_ids.find(docx(f"Call {OTHER}, topic {fx.TOPIC}", later, "Earlier: HORIZON-CL4-2025-09-AAA-BBB-CC-07"),
                           "docx")
    assert [c["identifier"] for c in found][:2] == [fx.TOPIC, OTHER]
    assert found[-1]["near_start"] is False


def test_detect_endpoint(tmp_path):
    with app(tmp_path) as client:
        post = lambda data, name="p.docx": client.post("/api/detect-ids", files={"file": (name, data)})
        assert post(docx(f"Topic {fx.TOPIC}")).json()["candidates"][0]["identifier"] == fx.TOPIC
        assert post(docx("No identifier.")).json() == {"candidates": []}
        assert post(b"MZ not a document", "a.exe").json()["error"]["code"] == "wrong_type"
        assert post(b"%PDF-1.4 broken").json()["error"]["code"] == "unreadable_file"


def test_concerns_of_a_finished_run(tmp_path):
    with app(tmp_path) as client:
        pid = application(client)
        upload(client, pid, fx.draft_docx())
        client.post(f"/api/proposals/{pid}/check")
        run_id = client.post(f"/api/proposals/{pid}/evaluate",
                             json={"acknowledge": True, "scenario": "disagree"}).json()["run_id"]
        assert finish(client, run_id)["status"] == "VALID"
        before = client.get(f"/api/runs/{run_id}/result").json()
        found = client.get(f"/api/runs/{run_id}/concerns").json()["concerns"]
        assert 0 < len(found) <= 3
        stored = " ".join(str(e) for e in before["evaluators"])
        for c in found:
            assert c["text"].rstrip(".")[-30:] in stored  # the evaluators' own words
            assert 1 <= c["raised_by"] <= c["evaluators"] == 5
        assert client.get(f"/api/runs/{run_id}/result").json() == before
        assert client.get("/api/runs/run_missing/concerns").status_code == 404


def test_finds_ids_in_a_pdf_including_a_repeated_page_header():
    header = f"Proposal {fx.TOPIC}"
    data = fx.pdf([[header, f"Text of page {n}."] for n in range(1, 5)])
    [found] = topic_ids.find(data, "pdf")
    assert found == {"identifier": fx.TOPIC, "where": "page 1", "page": 1, "count": 4, "near_start": True}


def test_content_controls_suffixes_and_look_alikes():
    from docx.oxml import OxmlElement
    document = Document()
    paragraph = document.add_paragraph(f"Topic ID: {fx.TOPIC}")._p
    control, content = OxmlElement("w:sdt"), OxmlElement("w:sdtContent")
    paragraph.addprevious(control)
    control.append(content)
    content.append(paragraph)
    out = io.BytesIO()
    document.save(out)
    assert ids(out.getvalue()) == [fx.TOPIC]
    assert ids(docx("Building on Horizon-2020 results.")) == []
    assert ids(b"HORIZON-CL3-2026-02\n-CS-ECCC-01", "txt") == [fx.TOPIC]
    assert ids(docx(f"File {fx.TOPIC}_PartB_v2.docx")) == [fx.TOPIC]


def test_concerns_prefer_the_shared_weakness_and_ignore_praise():
    from api import concerns
    shared = "The budget figures do not add up across the partners."
    criteria = [{"axis_id": x, "name": x, "median": 4, "threshold": 3} for x in ("excellence", "impact")]
    evaluator = lambda n: {"id": f"e{n}", "weaknesses": [shared, f"Only evaluator {n} noticed point number {n}."],
                           "criteria": [{"axis_id": "impact", "justification": "The risk plan is convincing."}]}
    found = concerns.build({"result": {"criteria": criteria, "evaluators": [evaluator(n) for n in range(5)]},
                            "protocol": {}})["concerns"]
    assert found[0]["text"] == shared and found[0]["raised_by"] == 5
    assert not any("convincing" in c["text"] for c in found)
