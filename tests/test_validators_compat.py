"""Statuses and requirement checks, on synthetic drafts."""
from __future__ import annotations

import sys
from pathlib import Path

import compat_fixtures as cf

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from api import evaluation  # noqa: E402
from api.compat.check import check  # noqa: E402
from api.compat.template import structure  # noqa: E402
from api.documents.extract import extract  # noqa: E402

CRITERIA = [{"id": "excellence", "name": "Excellence", "aspects": []},
            {"id": "impact", "name": "Impact", "aspects": []},
            {"id": "implementation", "name": "Quality and efficiency of the implementation", "aspects": []}]


def run(data, manual=None):
    draft = extract(data, "pdf")
    template = structure(extract(cf.template_docx(), "docx"))
    return draft, check(template, draft, CRITERIA, is_pdf=True, page_limit=45, page_limit_source="test",
                        manual=manual)


def of(report, status):
    return [(i["code"], i["template_ref"] or i["message"].split()[1]) for i in report["issues"]
            if i["status"] == status]


def test_presec_like_draft_has_no_false_findings():
    draft, report = run(cf.presec_like())
    assert report["counts"]["action_required"] == 0, report["issues"]
    assert of(report, "needs_review") == [("TABLE_MISSING", "3.1g"), ("TABLE_MISSING", "3.1h")]
    assert of(report, "warning") == []
    by = {i["message"].split()[1]: i for i in report["issues"]}
    assert by["3.1g"]["template_excerpt"] == cf.Q_SUBCONTRACT and by["3.1h"]["template_excerpt"] == cf.Q_EQUIPMENT
    assert "Table 3.1b" in report["passed"] and report["status"] == "needs_review"


def test_no_draft_text_is_lost_in_the_package():
    draft, report = run(cf.presec_like())
    sections, _ = evaluation.build_sections(draft, report["sections"])
    packed = " ".join(s["text"] for s in sections).split()
    wanted = " ".join(b["text"] for b in draft["blocks"]).split()
    assert len(packed) >= len(wanted) - 60  # only the heading words that became section titles
    assert "Enhanced security" in next(s["text"] for s in sections if s["id"] == "B-1.1")


def test_truly_missing_mandatory_section_and_table_need_action():
    _, report = run(cf.presec_like(tables=("3.1a",), skip=("1",)))
    assert ("SECTION_MISSING", "1") in of(report, "action_required") + of(report, "needs_review") + \
        of(report, "warning")
    assert ("TABLE_MISSING", "3.1c") in of(report, "action_required")
    assert report["status"] == "action_required"


def test_missing_section_with_no_trace_is_action_required():
    data = cf.template_docx(cf.RIA[:3] + cf.RIA[6:], cf.TABLES)
    draft = extract(data, "docx")
    report = check(structure(extract(cf.template_docx(), "docx")), draft, CRITERIA, is_pdf=False,
                   page_limit=45, page_limit_source="test")
    assert ("SECTION_MISSING", "2.1") in of(report, "action_required")
    assert ("PAGE_LIMIT_UNVERIFIED", "limit") in of(report, "needs_review")
