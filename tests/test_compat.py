"""Structure compatibility: deterministic, no model calls."""
from __future__ import annotations

import sys
from pathlib import Path

import casi_fixtures as fx

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from api import evaluation  # noqa: E402
from api.compat.check import check  # noqa: E402
from api.compat.template import structure  # noqa: E402
from api.documents.extract import extract  # noqa: E402

CRITERIA = [{"id": "excellence", "name": "Excellence", "aspects": []},
            {"id": "impact", "name": "Impact", "aspects": []},
            {"id": "implementation", "name": "Quality and efficiency of the implementation", "aspects": []}]


def template():
    return structure(extract(fx.template_pdf(), "pdf"))


def run(data: bytes, kind="docx", **extra):
    options = {"is_pdf": kind == "pdf", "page_limit": 45, "page_limit_source": "test", **extra}
    return check(template(), extract(data, kind), CRITERIA, **options)


def codes(report):
    return {i["code"] for i in report["issues"]}


def test_template_structure_comes_from_the_document():
    found = template()
    assert [s["number"] for s in found["sections"]] == [s[0] for s in fx.SECTIONS]
    assert [t["number"] for t in found["tables"]] == ["3.1a"]
    assert (found["page_limit"], found["page_limit_lump_sum"]) == (40, 45)


def test_complete_draft_has_nothing_to_do():
    report = run(fx.draft_docx())
    assert report["counts"]["action_required"] == 0 and all(c["covered"] for c in report["criteria"])


def test_missing_impact_is_reported_against_the_criterion():
    report = run(fx.draft_docx(skip=("2",)))
    assert {"SECTION_MISSING", "CRITERION_NOT_COVERED"} <= codes(report)
    assert report["status"] == "action_required"
    assert not next(c for c in report["criteria"] if c["id"] == "impact")["covered"]


def test_other_problems_are_named():
    assert "TABLE_MISSING" in codes(run(fx.draft_docx(table=False)))
    assert "PAGE_LIMIT_UNVERIFIED" in codes(run(fx.draft_docx()))
    pdf = fx.pdf([["1. Excellence"]] + [["some words here"]] * 3)
    assert "PAGE_LIMIT_EXCEEDED" in codes(run(pdf, "pdf", page_limit=2))
    short = fx.pdf([["1. Excellence", "1.1 Objectives and ambition", "Too short."]])
    assert {"SECTION_EMPTY", "UNREADABLE_CONTENT"} <= codes(run(short, "pdf"))


def test_package_keeps_all_draft_text_and_numbers_sections_by_template():
    data = fx.draft_docx(extra="Closing synthetic remark.")
    extracted = extract(data, "docx")
    sections, omitted = evaluation.build_sections(extracted, run(data)["sections"])
    ids = [s["id"] for s in sections]
    assert "B-1.1" in ids and "X-1" in ids and omitted == []  # the preamble is unassigned content
    joined = " ".join(s["text"] for s in sections)
    assert "Closing synthetic remark." in joined and "SYNTHETIC draft proposal" in joined
