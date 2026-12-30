"""EIC Pathfinder Open 2025 and 2026 (one stage, three criteria): synthetic documents, fake provider, no network."""
import io
import zipfile

import pytest

from casi_helpers import app, finish, upload
import casi_fixtures as fx
import eic_fixtures as eic_fx
from api.programmes import eic, registry

YEARS = [2025, 2026]


def topic(year):
    return f"HORIZON-EIC-{year}-PATHFINDEROPEN-01"


def rules(year):
    return registry.rules(topic(year))


@pytest.fixture
def client(tmp_path):
    with app(tmp_path) as running:
        yield running


def xlsx():
    out = io.BytesIO()
    with zipfile.ZipFile(out, "w") as archive:
        archive.writestr("xl/workbook.xml", "<workbook/>")
    return out.getvalue()


def proposal(client, year, data=None):
    made = client.post("/api/applications", json={"topic_id": topic(year), "title": "Synthetic", "stage": "full"})
    assert made.status_code == 201, made.text
    pid = made.json()["proposal_id"]
    sent = upload(client, pid, data or eic_fx.short_proposal(implementation=True), "full.pdf")
    assert sent.status_code == 201, sent.text
    return pid


def details(client, pid, organisations=3):
    return client.post(f"/api/proposals/{pid}/eic",
                       json={"organisations": organisations, "public_text_confirmed": True, "letter_ids": []})


def run(client, pid):
    started = client.post(f"/api/proposals/{pid}/evaluate",
                          json={"profile": "fake", "confirm_public": True, "proceed_anyway": True,
                                "acknowledge": True})
    assert started.status_code == 202, started.text
    run_id = started.json()["run_id"]
    finish(client, run_id)
    result = client.get(f"/api/runs/{run_id}/result")
    assert result.status_code == 200, result.text
    return run_id, result.json()


@pytest.mark.parametrize("year,limit,weights", [(2025, 20, [0.6, 0.2, 0.2]), (2026, 22, [0.5, 0.3, 0.2])])
def test_each_year_has_its_own_rules(client, year, limit, weights):
    found = client.get(f"/api/opportunities/{topic(year)}").json()
    assert not found["two_stage"]
    job = client.post("/api/rules-jobs", json={"topic_id": topic(year)}).json()
    assert job["state"] == "READY" and job["stage"] == "full"
    framework = client.get(f"/api/frameworks/{job['framework_id']}").json()
    assert [c["weight"] for c in framework["criteria"]] == weights
    assert [c["threshold"] for c in framework["criteria"]] == [4, 3.5, 3]
    assert framework["needs"] == {"letters": False, "budget_table": year == 2026}
    assert rules(year)["page_limit"] == limit


@pytest.mark.parametrize("year", YEARS)
def test_the_short_id_without_a_suffix_is_recognised(client, year):
    found = client.get(f"/api/opportunities/HORIZON-EIC-{year}-PATHFINDEROPEN")
    assert found.status_code == 200 and found.json()["topic_id"] == topic(year)


@pytest.mark.parametrize("year", YEARS)
def test_a_first_stage_is_refused(client, year):
    made = client.post("/api/applications", json={"topic_id": topic(year), "title": "x", "stage": "stage1"})
    assert made.status_code == 422 and "single full application" in made.text


def test_rules_of_one_year_cannot_be_attached_to_another(client):
    job = client.post("/api/rules-jobs", json={"topic_id": topic(2025)}).json()
    made = client.post("/api/applications", json={"topic_id": topic(2026), "title": "x", "stage": "full",
                                                  "framework_id": job["framework_id"]})
    assert made.status_code == 422


@pytest.mark.parametrize("year,measure", [(2025, "median"), (2026, "average")])
def test_evaluation_end_to_end_without_letters(client, year, measure):
    pid = proposal(client, year)
    assert details(client, pid).status_code == 200
    run_id, result = run(client, pid)
    report = result["programme_result"]
    assert report["valid"] and report["measure"] == measure and len(report["criteria"]) == 3
    assert "letters" not in report["eligibility"]["line"]
    assert ("budget_table_missing" in report["eligibility"]["issues"]) == (year == 2026)
    assert "deadline_passed" in report["eligibility"]["issues"]
    html = client.get(f"/api/runs/{run_id}/esr").text
    assert "Weighted total score" in html and measure in html


def test_a_budget_table_is_counted_and_never_read(client):
    pid = proposal(client, 2026)
    sent = upload(client, pid, xlsx(), "budget.xlsx", "budget_table")
    assert sent.status_code == 201, sent.text
    assert sent.json()["stats"] is None
    details(client, pid)
    _, result = run(client, pid)
    assert "budget_table_missing" not in result["programme_result"]["eligibility"]["issues"]


@pytest.mark.parametrize("year,role", [(2025, "budget_table"), (2025, "commitment_letter"),
                                       (2026, "commitment_letter")])
def test_documents_a_call_does_not_ask_for_are_refused(client, year, role):
    pid = proposal(client, year)
    assert upload(client, pid, eic_fx.letter(1), "x.pdf", role).status_code == 400


def evaluations(protocol, columns):
    ids = [d["id"] for d in protocol["dimensions"]]
    return {f"E{n}": {"scores": {i: columns[k][n] for k, i in enumerate(ids)}} for n in range(5)}


@pytest.mark.parametrize("year,expected,total", [
    (2025, [4.5, 3.5, 3.0], 4.0),       # medians
    (2026, [3.9, 3.5, 3.0], 3.6)])      # averages: Excellence falls below its threshold of 4
def test_median_and_average_are_applied_by_year(year, expected, total):
    _, protocol, _ = eic.framework(rules(year), "now")
    columns = [[2.0, 4.0, 4.5, 4.5, 4.5], [3.5] * 5, [3.0] * 5]
    out = eic.report(protocol, evaluations(protocol, columns), {"status": "VALID"}, None)
    assert [c["score"] for c in out["criteria"]] == expected
    assert out["total"] == total
    assert out["meets_thresholds"] == (year == 2025)


WORDS = ("amber birch cedar delta ember fjord glade heath iris juniper kelp larch moss nettle oak pine quartz "
         "reed sage thyme umber vale willow yarrow zinc").split()


def pdf(sections, annex_pages=0):
    pages = []  # every body line differs, or it would be removed as a running header
    for heading, count in sections:
        for n in range(count):
            lines = [(50, 800, heading, True)] if n == 0 else []
            pages.append(lines + [(50, 760, f"Synthetic {WORDS[len(pages)]} {heading[3:]} text.", False)])
    for n in range(annex_pages):
        lines = [(50, 800, "Annex", True)] if n == 0 else []
        pages.append(lines + [(50, 760, f"Synthetic {WORDS[len(pages)]} annex line.", False)])
    return fx.pdf(pages)


THREE = [("1. Excellence", 10), ("2. Impact", 6), ("3. Implementation", 4)]


@pytest.mark.parametrize("year", YEARS)
def test_annexes_are_outside_the_page_limit(year):
    from api.documents import extract
    found = eic.layout(extract.extract(pdf(THREE, annex_pages=5), "pdf"), rules(year))
    assert found["section_pages"] == 20 and found["cut_after_page"] is None


def test_implementation_pages_count_towards_the_limit():
    from api.documents import extract
    extracted = extract.extract(pdf([("1. Excellence", 10), ("2. Impact", 8), ("3. Implementation", 4)]), "pdf")
    assert eic.layout(extracted, rules(2025))["cut_after_page"] == 20
    assert eic.layout(extracted, rules(2026))["cut_after_page"] is None
