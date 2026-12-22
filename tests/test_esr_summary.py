"""The consolidated Evaluation Summary Report and the separate Audit report.

Reviewer text here is made up for the tests; the fake provider's own text is too thin to show merging.
"""
from __future__ import annotations

import io
import re
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent))

from casi_helpers import app  # noqa: E402
from docx import Document  # noqa: E402
from test_esr_report import comments, lines, make_run, section  # noqa: E402

from api import esr_report, esr_synthesis as synth  # noqa: E402

SAME_POINT = "The proposal is highly ambitious and goes beyond the state of the art."
TEXTS = [
    f"The objectives are pertinent and clearly structured. {SAME_POINT} However, the assumptions are not adequately justified.",
    f"Objectives are pertinent and clearly structured. {SAME_POINT} The methodology is not explained in sufficient detail.",
    f"{SAME_POINT} The assumptions are not adequately justified. The cited passage is the main supporting evidence.",
    f"The objectives are pertinent and clearly structured. {SAME_POINT} Open science measures are adequately considered.",
    f"{SAME_POINT} The methodology is not explained in sufficient detail. Gender dimension has been properly considered.",
]


def data_for(tmp_path, scenario="disagree", mutate=None):
    with app(tmp_path) as client:
        run_id = make_run(client, scenario)
        data = esr_report.assemble(client.app.state.service, run_id)
    for number, ev in enumerate(data["result"]["evaluators"]):
        for crit in ev["criteria"]:
            crit["justification"] = TEXTS[number] if crit["axis_id"] == "excellence" else crit["justification"]
        ev["weaknesses"], ev["strengths"], ev["improvement"] = [], [], ""
    if mutate:
        mutate(data)
    return data


def paragraphs(sec):
    return [b["text"] for b in sec["blocks"] if b["t"] == "comment"]


def test_one_consolidated_assessment_per_criterion_without_reviewer_voices(tmp_path):
    model = esr_report.build_model(data_for(tmp_path))
    bars = [s["bar"] for s in model["sections"]]
    assert bars == ["Evaluation Result", "Criterion 1 - Excellence", "Criterion 2 - Impact",
                    "Criterion 3 - Quality and efficiency of the implementation", "Overall comments", "About this report"]
    everything = " ".join(lines(model))
    assert not re.search(r"Evaluator [A-E]|LLM\d|All 5 reviewers|Scores given", everything)
    for sec in model["sections"][1:4]:
        assert 1 <= len(paragraphs(sec)) <= 6
    assert model["title"] == "Evaluation Summary Report (indicative)"


def test_a_point_made_by_several_reviewers_is_told_once(tmp_path):
    model = esr_report.build_model(data_for(tmp_path))
    text = " ".join(lines(model))
    assert text.count("highly ambitious and goes beyond the state of the art") == 1
    assert text.count("pertinent and clearly structured") == 1
    excellence = paragraphs(section(model, "Criterion 1 - Excellence"))
    assert excellence[0].startswith("The proposal is highly ambitious")      # best supported first
    assert not any("main supporting evidence" in p for p in excellence)    # filler about the evidence is dropped
    # strengths come before weaknesses
    kinds = [synth.polarity(p) for p in excellence]
    assert kinds == sorted(kinds, key=lambda k: k == "weakness")


def test_the_same_weakness_is_not_repeated_in_another_criterion(tmp_path):
    def same_everywhere(data):
        for ev in data["result"]["evaluators"]:
            for crit in ev["criteria"]:
                crit["justification"] = "The risk register is missing mitigation measures."
            ev["weaknesses"] = ["The risk register is missing mitigation measures."]
    model = esr_report.build_model(data_for(tmp_path, mutate=same_everywhere))
    assert " ".join(lines(model)).count("risk register is missing mitigation measures") == 1
    # a criterion left without its own comment says why, instead of repeating
    assert any("No separate reviewer comment remains" in p for s in model["sections"][1:4] for p in paragraphs(s))


def test_every_sentence_comes_from_stored_reviewer_or_chair_text(tmp_path):
    data = data_for(tmp_path)
    model = esr_report.build_model(data)
    norm = lambda t: " ".join(t.lower().split())  # noqa: E731
    stored = norm(" ".join(
        [c["justification"] for e in data["result"]["evaluators"] for c in e["criteria"]]
        + [t for e in data["result"]["evaluators"] for t in e.get("critical_assumptions") or []]
        + [str(v) for v in (data["result"]["consensus"]["chair"].get("output") or data["result"]["consensus"]["chair"]).values()]))
    for sec in model["sections"][1:4]:
        for p in paragraphs(sec):
            if p.startswith(("To improve: ", "No separate", "Reviewers differed")):  # these are built from stored scores
                continue
            for sentence in synth.sentences(p):
                assert norm(sentence).rstrip(".") in stored, sentence


def test_summary_has_score_threshold_recommendation_confidence_and_key_points(tmp_path):
    model = esr_report.build_model(data_for(tmp_path))
    result = section(model, "Evaluation Result")
    assert result["blocks"][0]["text"].startswith("Total score: ") and "(Threshold: 10)" in result["blocks"][0]["text"]
    rows = dict(result["blocks"][1]["rows"])
    assert rows["Outcome category (indicative)"] and rows["Confidence in this result"] == "Medium"
    assert rows["Agreement between reviewers"].startswith("Very High")
    first = section(model, "Criterion 1 - Excellence")["blocks"]
    assert re.match(r"Score: \d\.\d\d \(Threshold: 3 / 5\.00, Weight: -\)", first[0]["text"])
    agreement = next(b["text"] for b in first if b["t"] == "para")
    assert "median" in agreement and "mean" in agreement
    overall = section(model, "Overall comments")
    assert any(b["t"] == "sub" and b["text"] == "Key points to improve" for b in overall["blocks"])
    assert [b["text"][:2] for b in overall["blocks"] if b["t"] == "para"][0] == "1."


def test_a_disagreement_is_reported_only_when_it_matters(tmp_path):
    def small(data):          # one reviewer half a point away, nobody below the threshold
        data["result"]["consensus"]["thresholds"]["excellence"] = {"median_meets": True, "n_below": 0, "threshold": 3}
        scores = data["result"]["criteria"][0]["scores"]
        for i, key in enumerate(scores):
            scores[key] = 3.5 if i else 3.0
    quiet = esr_report.build_model(data_for(tmp_path, mutate=small))
    assert not any("differed" in p for p in paragraphs(section(quiet, "Criterion 1 - Excellence")))

    def real(data):           # median meets the threshold but two reviewers are below it, and a minority view exists
        data["result"]["consensus"]["thresholds"]["excellence"] = {"median_meets": True, "n_below": 2, "threshold": 3}
        scores = data["result"]["criteria"][0]["scores"]
        for i, key in enumerate(scores):
            scores[key] = 2.5 if i < 2 else 3.5
        chair = data["result"]["consensus"]["chair"]
        chair = chair.get("output", chair)
        chair["minority_views"] = [{"dimension_id": "excellence", "evaluator_label": "Evaluator B",
                                    "position": "The TRL claims are not credible.", "chair_assessment": "Partly evidence-based."}]
    loud = esr_report.build_model(data_for(tmp_path, mutate=real))
    note = [p for p in paragraphs(section(loud, "Criterion 1 - Excellence")) if p.startswith("Reviewers differed")]
    assert len(note) == 1 and "2 of 5 scored below the threshold of 3" in note[0]
    assert "minority view" in note[0] and "Evaluator B" not in note[0]      # who it was is kept for the audit report


def test_nothing_is_lost_it_moves_to_the_audit_report(tmp_path):
    data = data_for(tmp_path)
    audit = esr_report.build_audit_model(data)
    text = " ".join(lines(audit))
    for ev in data["result"]["evaluators"]:
        for crit in ev["criteria"]:
            assert crit["justification"] in text
    assert "The five reviewers' scores" in text and "Sealed record" in text and "Technical appendix" in text
    assert audit["title"] == "Evaluation Audit Report (indicative)"
    # scores and totals are the stored ones in both reports
    summary = esr_report.build_model(data)
    for c in data["result"]["criteria"]:
        assert f"Score: {c['median']:.2f} (" in " ".join(lines(summary)) and f"Score: {c['median']:.2f} (" in text


def test_audit_routes_and_files(tmp_path):
    with app(tmp_path) as client:
        run_id = make_run(client, "disagree", title='<b>Hostile</b> & "title"')
        html = client.get(f"/api/runs/{run_id}/esr/audit")
        assert html.status_code == 200 and "<b>Hostile</b>" not in html.text and "&lt;b&gt;Hostile" in html.text
        assert "Evaluation Audit Report (indicative)" in html.text and "default-src 'none'" in html.headers["content-security-policy"]
        for path, ext in ((f"/api/runs/{run_id}/esr/audit?download=1", "html"), (f"/api/runs/{run_id}/esr/audit.docx?download=1", "docx"),
                          (f"/api/runs/{run_id}/esr?download=1", "html")):
            name = re.search(r'filename="([^"]+)"', client.get(path).headers["content-disposition"]).group(1)
            assert re.fullmatch(r"[A-Za-z0-9 ._-]+", name) and name.endswith(ext)
        assert "Audit" in re.search(r'filename="([^"]+)"', client.get(f"/api/runs/{run_id}/esr/audit.docx?download=1")
                                    .headers["content-disposition"]).group(1)
        assert Document(io.BytesIO(client.get(f"/api/runs/{run_id}/esr/audit.docx").content))
        summary = Document(io.BytesIO(client.get(f"/api/runs/{run_id}/esr.docx").content))
        assert not any("Evaluator A" in p.text for p in summary.paragraphs)
        with client.app.state.service.connect() as con:
            con.execute("UPDATE runs SET status='FAILED' WHERE id=?", (run_id,))
        for path in ("/esr/audit", "/esr/audit.docx"):
            assert client.get(f"/api/runs/{run_id}{path}").status_code == 409
        assert client.get("/api/runs/run_nope/esr/audit").status_code == 404


def test_the_summary_is_shorter_than_the_audit_report(tmp_path):
    data = data_for(tmp_path)
    assert len(" ".join(lines(esr_report.build_model(data)))) < 0.6 * len(" ".join(lines(esr_report.build_audit_model(data))))


def test_synthesis_helpers():
    assert synth.sentences("It is e.g. clear. Next point here.") == ["It is e.g. clear.", "Next point here."]
    assert synth.tidy("However, the plan is vague") == "The plan is vague."
    assert synth.similarity("Weakness 1 is here", "Weakness 2 is here") < synth.SAME
