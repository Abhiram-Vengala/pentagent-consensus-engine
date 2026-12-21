"""The Improve step: plan from a finished run, merge, verified quotes, progress, carry-over, downloads, wording.

Everything runs on the fake profile and fake documents. A live model is never called.
"""
from __future__ import annotations

import io
import json
import re
from types import SimpleNamespace

import pytest
from docx import Document

import casi_fixtures as fx
from casi_helpers import app, application, finish, ready_framework, upload

from api import engine
from api import profiles as profile_registry
from api.improve import build, carry, findings, render, structure
from api.improve.corpus import Corpus

EXTRA = "We will use e-learning and elearning. The budget is TBD by partners. [TODO] write this."


def seed(client, scenario="agree", draft=None, title=None, pid=None):
    """A finished fake run; returns (run_id, proposal_id)."""
    if pid is None:
        if title is None:
            pid = application(client)
        else:
            job = ready_framework(client)
            pid = client.post("/api/applications", json={"topic_id": fx.TOPIC, "title": title,
                                                         "framework_id": job["framework_id"]}).json()["proposal_id"]
    assert upload(client, pid, draft or fx.draft_docx(extra=EXTRA)).status_code == 201
    response = client.post(f"/api/proposals/{pid}/evaluate", json={"acknowledge": True, "scenario": scenario})
    assert response.status_code == 202, response.text
    run_id = response.json()["run_id"]
    assert finish(client, run_id)["status"] == "VALID"
    return run_id, pid


def draft(*paragraphs):
    """The standard fake draft with each given text as its own paragraph at the end."""
    document = Document(io.BytesIO(fx.draft_docx()))
    for text in paragraphs:
        document.add_paragraph(text)
    out = io.BytesIO()
    document.save(out)
    return out.getvalue()


def store_plan(client, run_id, mutate=None):
    """Build the plan from the stored run, after ``mutate(data)`` has changed what the reviewers said, and keep it.
    The fake reviewers' wording depends on a hash of the text, so tests that need a certain finding put it here."""
    data = data_of(client, run_id)
    if mutate:
        mutate(data)
    plan = build.build_plan(data)
    with client.app.state.service.connect() as con:
        con.execute("INSERT OR REPLACE INTO improve_plans VALUES (?,?,?,?)",
                    (run_id, data["version"]["proposal_id"], json.dumps(plan, ensure_ascii=False), plan["built_at"]))
    return plan


def vague_passage(data):
    quote = " ".join(fx.body("Objectives and ambition").split()[:9])
    for ev in data["result"]["evaluators"]:
        ev["weaknesses"] = [f"The passage \u201c{quote}\u201d is vague."]
        ev["improvement"], ev["critical_assumptions"] = [], []


def items_of(plan):
    return [i for s in plan["steps"] for i in s["items"]]


def data_of(client, run_id):
    return build.assemble(client.app.state.service, run_id)


@pytest.fixture()
def client(tmp_path):
    with app(tmp_path) as c:
        yield c


# ---- the plan -----------------------------------------------------------------------------------------

def test_plan_from_a_seeded_run(client):
    run_id, _ = seed(client)
    response = client.get(f"/api/runs/{run_id}/improve")
    assert response.status_code == 200
    plan = response.json()
    assert plan["title"] == "PENTAGENT: Final Sequential Revision Instructions"
    assert "Indicative, not an official evaluation result" in plan["notice"]
    assert plan["steps"][0]["number"] == 1 and plan["steps"][0]["name"] == "FIX STRUCTURE AND REMOVE DRAFTING CONTENT"
    assert [s["number"] for s in plan["steps"]] == list(range(1, len(plan["steps"]) + 1))
    for step in plan["steps"]:
        for index, item in enumerate(step["items"], start=1):
            assert item["number"] == f"{step['number']}.{index}"
            assert item["action"] in ("Remove", "Replace", "Add", "Clarify", "Fix")
            assert item["priority"] in ("high", "medium", "low")
            assert item["why"] and item["instruction"] and item["status"] == "open"
    assert plan["summary"]["items"] == len(items_of(plan)) and plan["summary"]["open"] == plan["summary"]["items"]
    # built once and kept: the same ids come back
    again = client.get(f"/api/runs/{run_id}/improve").json()
    assert [i["id"] for i in items_of(again)] == [i["id"] for i in items_of(plan)]


def test_template_steps_use_the_drafts_own_heading_in_template_order(client):
    run_id, _ = seed(client)
    # reviewers point at text in the quality section first, then impact, then excellence
    quotes = [" ".join(fx.body(t).split()[:9]) for t in ("Work plan and resources", "Measures to maximise impact",
                                                           "Objectives and ambition")]

    def point(data):
        for ev in data["result"]["evaluators"]:
            ev["weaknesses"] = [f"Staffing is not justified at all in \u201c{quotes[0]}\u201d, so costs look arbitrary.",
                                f"Dissemination channels remain generic: \u201c{quotes[1]}\u201d offers nothing specific.",
                                f"Ambition lacks measurable targets, see \u201c{quotes[2]}\u201d for the claims."]
            ev["improvement"], ev["critical_assumptions"] = [], []

    plan = store_plan(client, run_id, point)
    names = [s["name"] for s in plan["steps"]]
    assert names[0].startswith("FIX STRUCTURE")
    assert names[1:4] == ["Excellence", "Impact", "Quality and efficiency of the implementation"]


# ---- STEP 1 -------------------------------------------------------------------------------------------

def test_step_one_from_compatibility_issues():
    corpus = Corpus([{"id": "B-1.1", "title": "Objectives", "text": "The guidance for this section says: describe the objectives of your project clearly.\nOur own text."}])
    report = {"sections": [{"number": "1.2", "title": "Methodology", "matched": False},
                           {"number": "1.1", "title": "Objectives", "matched": True, "draft_title": "Aims"}],
              "issues": [
                  {"code": "SECTION_MISSING", "status": "action_required", "message": "Section 1.2 is missing.",
                   "template_ref": "1.2", "template_excerpt": "Describe the methodology."},
                  {"code": "SECTION_RENAMED", "status": "warning", "message": "Renamed.", "template_ref": "1.1"},
                  {"code": "INSTRUCTIONS_LEFT", "status": "action_required", "message": "Template text left.",
                   "evidence": {"excerpt": "The guidance for this section says: describe the objectives of your project clearly."}},
                  {"code": "PAGE_LIMIT_EXCEEDED", "status": "action_required", "message": "Too long.", "how_to_fix": "Cut."}]}
    items = structure.build(report, corpus)
    by_code = {i["code"]: i for i in items}
    assert by_code["SECTION_MISSING"]["action"] == "Add" and "[Add:" in by_code["SECTION_MISSING"]["instruction"]
    assert by_code["SECTION_RENAMED"]["action"] == "Fix" and "\u201cAims\u201d" in by_code["SECTION_RENAMED"]["instruction"]
    left = by_code["INSTRUCTIONS_LEFT"]
    assert left["action"] == "Remove" and left["location"] is not None and left["location"].paragraph_start.startswith("The guidance")
    assert by_code["PAGE_LIMIT_EXCEEDED"]["priority"] == "high"
    assert [i["code"] for i in items][0] == "INSTRUCTIONS_LEFT"  # drafting content first


def test_step_one_finds_placeholders_in_the_draft_and_marks_where(client):
    run_id, _ = seed(client)
    plan = client.get(f"/api/runs/{run_id}/improve").json()
    texts = " ".join(i["instruction"] for i in plan["steps"][0]["items"])
    assert "TBD" in texts or "[TODO]" in texts
    placeholder = next(i for i in plan["steps"][0]["items"] if i["kind"] == "structure" and i["action"] == "Remove")
    assert placeholder["where"]["verified"] is True and placeholder["where"]["paragraph_start"]


def test_terminology_replacement_only_when_it_is_provable():
    sections = [{"id": "B-1", "title": "A", "text": "We teach e-learning. Our e-learning is good.\nMore e-learning here and elearning once."}]
    items = structure.terminology(Corpus(sections))
    assert items and items[0]["replacements"] and not items[0]["needs_review"]
    tie = structure.terminology(Corpus([{"id": "B-1", "title": "A", "text": "One e-learning.\nOne elearning."}]))
    assert tie and tie[0]["needs_review"] and not tie[0].get("replacements")
    assert structure.terminology(Corpus([{"id": "B-1", "title": "A", "text": "Only e-learning here, always."}])) == []


# ---- reviewers' findings ------------------------------------------------------------------------------

def test_findings_are_merged_and_counted(client):
    run_id, _ = seed(client)
    data = data_of(client, run_id)
    for number, ev in enumerate(data["result"]["evaluators"]):
        ev["weaknesses"] = ["The data management plan is not described."] if number < 3 else []
        ev["improvement"] = []
        ev["critical_assumptions"] = []
    plan = build.build_plan(data)
    merged = [i for i in items_of(plan) if "data management plan" in i["finding"].lower()]
    assert len(merged) == 1
    assert merged[0]["raised_by"]["count"] == 3 and merged[0]["raised_by"]["total"] == 5
    assert "raised by 3 of 5 reviewers" in merged[0]["why"]


def test_numbers_make_findings_different():
    assert findings.similarity("Weakness 1", "Weakness 2") < 0.72
    assert findings.similarity("The plan is vague.", "The plan is vague") >= 0.72


def test_unanimous_items_come_first_and_minority_items_last(client):
    run_id, _ = seed(client)
    data = data_of(client, run_id)
    for number, ev in enumerate(data["result"]["evaluators"]):
        ev["weaknesses"] = ["Exploitation routes are missing."] + (["Gender dimension is thin."] if number == 0 else [])
        ev["improvement"], ev["critical_assumptions"] = [], []
    plan = build.build_plan(data)
    general = next(s for s in plan["steps"] if s["name"].startswith("POINTS FOR THE WHOLE"))["items"]
    texts = [i["finding"] for i in general]
    assert texts.index("Exploitation routes are missing.") < texts.index("Gender dimension is thin.")
    minority = next(i for i in general if i["finding"] == "Gender dimension is thin.")
    assert minority["minority"] is True and minority["priority"] in ("low", "medium")
    assert "only one reviewer" in minority["why"].lower() and "1 of 5" in minority["why"]
    first = next(i for i in general if i["finding"] == "Exploitation routes are missing.")
    assert first["priority"] == "high"


def test_only_verified_quotes_are_shown_as_locations(client):
    run_id, _ = seed(client)
    data = data_of(client, run_id)
    real = fx.body("Objectives and ambition")
    real_quote = " ".join(real.split()[:9])
    fake_quote = "A sentence that the applicant never wrote anywhere"
    for number, ev in enumerate(data["result"]["evaluators"]):
        ev["weaknesses"] = ([f"The passage \u201c{real_quote}\u201d is vague."] if number < 2 else
                            [f"The passage \u201c{fake_quote}\u201d is vague."] if number < 4 else [])
        ev["improvement"], ev["critical_assumptions"] = [], []
    plan = build.build_plan(data)
    items = items_of(plan)
    good = next(i for i in items if real_quote in i["finding"])
    bad = next(i for i in items if fake_quote in i["finding"])
    assert good["where"]["verified"] is True and good["ref"]
    assert bad["where"]["verified"] is False and "location not found" in bad["where"]["note"].lower()
    assert bad["ref"] is None and bad["action"] != "Replace"
    # no instruction offers the unverified passage as something found in the draft
    assert f"beginning \u201c{fake_quote[:20]}" not in json.dumps(plan, ensure_ascii=False)


@pytest.mark.parametrize("scenario", ["agree", "disagree", "omission"])
def test_add_items_never_invent_content(client, scenario):
    run_id, _ = seed(client, scenario)
    plan = client.get(f"/api/runs/{run_id}/improve").json()
    adds = [i for i in items_of(plan) if i["action"] == "Add"]
    for item in adds:
        assert "[Add:" in item["instruction"]
        invented = set(re.findall(r"\d+", item["instruction"])) - set(re.findall(r"\d+", item["finding"] + item["title"]))
        assert not invented, (item["instruction"], invented)
    # and in a plan with a missing section the placeholder, not text, is offered
    report = {"sections": [], "issues": [{"code": "SECTION_MISSING", "status": "action_required", "message": "Missing.",
                                           "template_ref": "2.3", "template_excerpt": "Explain the 12 partners."}]}
    only = structure.build(report, Corpus([]))[0]
    assert only["action"] == "Add" and "[Add:" in only["instruction"]


# ---- progress -----------------------------------------------------------------------------------------

def test_item_status_is_saved_and_reloaded(tmp_path):
    with app(tmp_path) as c:
        run_id, _ = seed(c)
        item = items_of(c.get(f"/api/runs/{run_id}/improve").json())[0]
        done = c.put(f"/api/runs/{run_id}/improve/items/{item['id']}", json={"status": "done", "note": "  changed   in v2 "})
        assert done.status_code == 200 and done.json()["status"] == "done" and done.json()["note"] == "changed in v2"
        assert c.put(f"/api/runs/{run_id}/improve/items/{item['id']}", json={"status": "bogus"}).status_code == 400
        assert c.put(f"/api/runs/{run_id}/improve/items/it_nope", json={"status": "done"}).status_code == 404
    with app(tmp_path) as c:  # a new process reads the same database
        plan = c.get(f"/api/runs/{run_id}/improve").json()
        saved = next(i for i in items_of(plan) if i["id"] == item["id"])
        assert saved["status"] == "done" and saved["note"] == "changed in v2"
        assert plan["summary"]["done"] == 1
        c.put(f"/api/runs/{run_id}/improve/items/{item['id']}", json={"status": "skipped"})
        assert c.get(f"/api/runs/{run_id}/improve").json()["summary"]["skipped"] == 1


def test_not_valid_runs_get_a_plain_409(client):
    run_id, _ = seed(client)
    for status in ("FAILED", "INVALID", "RUNNING"):
        with client.app.state.service.connect() as con:
            con.execute("UPDATE runs SET status=? WHERE id=?", (status, run_id))
        for path in ("improve", "improve.md", "improve.docx"):
            response = client.get(f"/api/runs/{run_id}/{path}")
            assert response.status_code == 409, (status, path)
            assert response.json()["error"]["code"] == "improve_not_available"
            assert "Traceback" not in response.text
    assert client.get("/api/runs/run_missing/improve").status_code == 404


def test_the_origin_check_still_applies(client):
    run_id, _ = seed(client)
    item = items_of(client.get(f"/api/runs/{run_id}/improve").json())[0]
    evil = {"Origin": "https://evil.example"}
    put = client.put(f"/api/runs/{run_id}/improve/items/{item['id']}", json={"status": "done"}, headers=evil)
    post = client.post(f"/api/runs/{run_id}/improve/items/{item['id']}/suggest", json={}, headers=evil)
    assert put.status_code == 403 and put.json()["error"]["code"] == "origin_not_allowed"
    assert post.status_code == 403
    assert client.get(f"/api/runs/{run_id}/improve").json()["summary"]["done"] == 0


# ---- carry-over ---------------------------------------------------------------------------------------

def test_carry_over_between_two_versions(client):
    run1, pid = seed(client, draft=draft("The budget is TBD by partners.", "Please [TODO] write this."))
    plan1 = client.get(f"/api/runs/{run1}/improve").json()
    tbd = next(i for i in plan1["steps"][0]["items"] if "TBD" in i["instruction"])
    todo = next(i for i in plan1["steps"][0]["items"] if "[TODO]" in i["instruction"])
    client.put(f"/api/runs/{run1}/improve/items/{tbd['id']}", json={"status": "done"})
    client.put(f"/api/runs/{run1}/improve/items/{todo['id']}", json={"status": "skipped", "note": "later"})
    # version 2: TBD is gone, [TODO] is still there, a new placeholder appears
    run2, _ = seed(client, pid=pid, draft=draft("Please [TODO] write this.", "The timeline is to be completed."))
    plan2 = client.get(f"/api/runs/{run2}/improve").json()
    change = plan2["change"]
    assert change["previous_run_id"] == run1 and change["previous_version"] == 1
    structural = [i for i in plan2["steps"][0]["items"]]
    labels = {i["fingerprint"]: i["change"] for i in structural}
    assert "still_open" in labels.values() and "new" in labels.values()
    assert any(g["label"] == "fixed" and "TBD" in (g["finding"] + g["title"]) for g in change["fixed"]) or change["counts"]["fixed"] >= 1
    still = next(i for i in structural if i["change"] == "still_open")
    assert still["status"] in ("open", "skipped")
    # the fake profile cannot show a real fix of a reviewer finding, so those are never called fixed
    assert change["comparable"] is False
    reviewer_gone = [g for g in change["fixed"] if g["label"] == "fixed" and g["criterion"]]
    assert not reviewer_gone
    assert isinstance(change["score_changes"], list)


def _item(fp, kind, finding, criterion="C1", number="2.1"):
    return {"id": "it_" + fp, "number": number, "title": finding, "finding": finding, "fingerprint": fp, "kind": kind,
            "criterion": {"id": criterion}, "members": [finding]}


def _plan(*items):
    return {"steps": [{"number": 2, "items": list(items)}]}


def test_carry_labels_fixed_still_open_new_and_needs_review():
    old = _plan(_item("a", "finding", "Exploitation routes are missing."),
                _item("b", "finding", "The consortium lacks an industrial partner."),
                _item("c", "finding", "Ethics self-assessment is not addressed anywhere."))
    new = _plan(_item("a2", "finding", "Exploitation routes are missing."),
                _item("n", "finding", "Open science practices are weak."),
                _item("c2", "finding", "Ethics self assessment is not addressed."))
    gone = carry.carry(old, {"it_a": {"status": "done", "note": "x"}}, new, fair=True)
    by_id = {i["fingerprint"]: i for i in items_of(new)}
    assert by_id["a2"]["change"] == "still_open" and by_id["a2"].get("reopened") is True
    assert by_id["n"]["change"] == "new"
    labels = {g["id"]: g["label"] for g in gone}
    assert labels["it_b"] == "fixed"
    # not fair to compare: never "fixed"
    old2 = _plan(_item("b", "finding", "The consortium lacks an industrial partner."))
    gone = carry.carry(old2, {}, _plan(), fair=False)
    assert gone[0]["label"] == "needs_review"


def test_unsure_cases_are_needs_review_not_fixed():
    old = _plan(_item("c", "finding", "The ethics self assessment is not addressed anywhere in the text."))
    new = _plan(_item("c2", "finding", "The ethics self assessment is not addressed anywhere."))  # similar, not the same id
    new["steps"][0]["items"][0]["fingerprint"] = "other"
    for item in items_of(old) + items_of(new):
        item["members"] = [item["finding"]]
    gone = carry.carry(old, {}, new, fair=True)
    assert all(g["label"] != "fixed" for g in gone)


# ---- downloads ----------------------------------------------------------------------------------------

def test_markdown_follows_the_format(client):
    run_id, _ = seed(client)
    response = client.get(f"/api/runs/{run_id}/improve.md?download=1")
    assert response.status_code == 200 and response.headers["x-content-type-options"] == "nosniff"
    text = response.text
    lines = text.splitlines()
    assert lines[0] == "PENTAGENT: Final Sequential Revision Instructions"
    assert "STEP 1: FIX STRUCTURE AND REMOVE DRAFTING CONTENT" in lines
    assert re.search(r"(?m)^1\.1 .+", text) and re.search(r"(?m)^Why: .+Priority: (high|medium|low)\.$", text)
    assert "Indicative, not an official evaluation result" in text
    name = re.search(r'filename="([^"]+)"', response.headers["content-disposition"]).group(1)
    assert re.fullmatch(r"[A-Za-z0-9 ._-]+", name) and name.endswith(".md")
    assert "[Add:" in text and "\\[Add:" not in text


def test_docx_matches_the_markdown(client):
    run_id, _ = seed(client)
    response = client.get(f"/api/runs/{run_id}/improve.docx?download=1")
    assert response.status_code == 200
    assert response.headers["content-type"].startswith("application/vnd.openxmlformats")
    name = re.search(r'filename="([^"]+)"', response.headers["content-disposition"]).group(1)
    assert re.fullmatch(r"[A-Za-z0-9 ._-]+", name) and name.endswith(".docx")
    paragraphs = [p.text for p in Document(io.BytesIO(response.content)).paragraphs]
    assert paragraphs[0] == "PENTAGENT: Final Sequential Revision Instructions"
    assert "STEP 1: FIX STRUCTURE AND REMOVE DRAFTING CONTENT" in paragraphs
    assert any(re.match(r"^1\.1 ", p) for p in paragraphs)
    markdown = client.get(f"/api/runs/{run_id}/improve.md").text
    numbers_md = re.findall(r"(?m)^(\d+\.\d+) ", markdown)
    numbers_docx = [m.group(1) for p in paragraphs if (m := re.match(r"^(\d+\.\d+) ", p))]
    assert numbers_md == numbers_docx


def test_a_hostile_title_is_neutralised_in_markdown_docx_and_file_names(tmp_path):
    hostile = '<script>alert(1)</script> [x](javascript:alert(1)) `tick` # *bold* & "q"'
    with app(tmp_path) as c:
        run_id, _ = seed(c, title=hostile)
        markdown = c.get(f"/api/runs/{run_id}/improve.md").text
        assert "<script>" not in markdown and "`tick`" not in markdown
        assert not re.search(r"(?<!\\)\]\(", markdown)  # no unescaped link opening
        assert "&lt;script&gt;" in markdown
        docx = c.get(f"/api/runs/{run_id}/improve.docx?download=1")
        assert docx.status_code == 200 and Document(io.BytesIO(docx.content))
        for kind in ("md", "docx"):
            header = c.get(f"/api/runs/{run_id}/improve.{kind}?download=1").headers["content-disposition"]
            name = re.search(r'filename="([^"]+)"', header).group(1)
            assert re.fullmatch(r"[A-Za-z0-9 ._-]+", name), name
        plan = c.get(f"/api/runs/{run_id}/improve").json()
        assert plan["proposal_title"] == hostile  # the data is kept as it is; the page escapes it when drawing
    assert render.md("# heading\n- list\n> quote\n1. one") == "\\# heading\n\\- list\n&gt; quote\n\\1. one"
    assert render.md("[a](b) ![i](u) [ref]: x") != "[a](b) ![i](u) [ref]: x"
    assert render.md("Do this. [Add: your facts]") == "Do this. [Add: your facts]"


# ---- suggested wording --------------------------------------------------------------------------------

class StubProvider:
    def __init__(self, text):
        self.text, self.requests = text, []

    async def complete(self, request):
        self.requests.append(request)
        return SimpleNamespace(text=json.dumps({"suggested_text": self.text}), input_tokens=10, output_tokens=5,
                               resolved_model="stub")


def _replace_item(client, run_id):
    store_plan(client, run_id, vague_passage)
    plan = client.get(f"/api/runs/{run_id}/improve").json()
    return next(i for i in items_of(plan) if i["action"] == "Replace"), plan


def _allow_live(monkeypatch, name="dev-free"):
    for var in profile_registry.key_vars(name, engine.load_profile(name)):
        monkeypatch.setenv(var, "test-key")


def test_suggested_wording_is_gated_by_the_confirmation(client, monkeypatch):
    run_id, _ = seed(client)
    item, _ = _replace_item(client, run_id)
    path = f"/api/runs/{run_id}/improve/items/{item['id']}/suggest"
    stub = StubProvider("not used")
    client.app.state.improve_provider = stub
    refused = client.post(path, json={"profile": "dev-free"})
    assert refused.status_code == 409 and refused.json()["error"]["code"] == "confirm_public_required"
    monkeypatch.delenv("OPENROUTER_API_KEY", raising=False)
    assert client.post(path, json={"profile": "nope", "confirm_public": True}).status_code == 400
    assert stub.requests == []  # no model was called without the confirmation


def test_fake_profile_returns_a_marked_stand_in(client):
    run_id, _ = seed(client)
    item, _ = _replace_item(client, run_id)
    response = client.post(f"/api/runs/{run_id}/improve/items/{item['id']}/suggest", json={"profile": "fake"})
    assert response.status_code == 200
    body = response.json()
    assert body["stand_in"] is True and body["status"] == "stand_in" and "no model wrote this" in body["text"]
    assert body["label"] == "Suggested wording, check every fact before using it"
    saved = next(i for i in items_of(client.get(f"/api/runs/{run_id}/improve").json()) if i["id"] == item["id"])
    assert saved["suggestion"]["text"] == body["text"]


def test_only_replace_items_can_get_wording(client):
    run_id = seed(client)[0]
    _, plan = _replace_item(client, run_id)
    other = next(i for i in items_of(plan) if i["action"] != "Replace")
    response = client.post(f"/api/runs/{run_id}/improve/items/{other['id']}/suggest", json={"profile": "fake"})
    assert response.status_code == 409 and response.json()["error"]["code"] == "suggest_not_available"


def test_added_numbers_and_names_are_flagged(client, monkeypatch):
    run_id, _ = seed(client)
    item, _ = _replace_item(client, run_id)
    _allow_live(monkeypatch)
    path = f"/api/runs/{run_id}/improve/items/{item['id']}/suggest"
    paragraph = Corpus(data_of(client, run_id)["sections"]).paragraph(item["ref"]["section_id"], item["ref"]["line"])

    stub = StubProvider(paragraph + " in plain words and short sentences")
    client.app.state.improve_provider = stub
    clean = client.post(path, json={"profile": "dev-free", "confirm_public": True})
    assert clean.status_code == 200, clean.text
    assert clean.json()["status"] == "ok" and clean.json()["flagged"] == [] and clean.json()["stand_in"] is False
    # the model saw this paragraph and the finding, nothing else from the draft
    sent = stub.requests[0].user
    assert paragraph in sent and fx.body("Impact") not in sent

    client.app.state.improve_provider = StubProvider(paragraph + " with 42 partners led by Fraunhofer")
    flagged = client.post(path, json={"profile": "dev-free", "confirm_public": True}).json()
    assert flagged["status"] == "needs_review" and flagged["flagged"]
    assert any("42" in f for f in flagged["flagged"])

    client.app.state.improve_provider = StubProvider(paragraph)
    assert client.post(path, json={"profile": "dev-free", "confirm_public": True}).status_code == 409  # unchanged text
