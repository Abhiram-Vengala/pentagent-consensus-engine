"""Reading a template: requirements come from its own sentences. Two differently shaped templates."""
from __future__ import annotations

import sys
from pathlib import Path

import compat_fixtures as cf

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from api.compat.template import structure  # noqa: E402
from api.documents.extract import extract  # noqa: E402


def read(data):
    return structure(extract(data, "docx" if data[:2] == b"PK" else "pdf"), "sha")


def test_hints_are_kept_apart_from_titles():
    found = read(cf.template_docx())
    by = {s["number"]: s for s in found["sections"]}
    assert list(by) == [s[0] for s in cf.RIA]
    assert by["1.1"]["title"] == "Objectives and ambition" and by["1.1"]["page_hint"] == "[e.g. 4 pages]"
    assert by["2.3"]["title"] == "Summary" and by["2.3"]["requirement"] == "optional"
    assert "17 pages for topics" in by["3.1"]["page_hint"] and by["3.1"]["requirement"] == "mandatory"
    assert by["1.2"]["requirement"] == "mandatory"  # "where relevant" is about one item, not the section


def test_conditional_tables_keep_the_quoted_sentence():
    tables = {t["number"]: t for t in read(cf.template_docx())["tables"]}
    assert tables["3.1g"]["requirement"] == tables["3.1h"]["requirement"] == "conditional"
    assert tables["3.1g"]["source_quote"] == cf.Q_SUBCONTRACT and tables["3.1h"]["source_quote"] == cf.Q_EQUIPMENT
    assert all(tables[f"3.1{x}"]["requirement"] == "mandatory" for x in "abcdef")


def test_a_different_template_needs_no_special_code():
    found = read(cf.template_docx(cf.OTHER, cf.OTHER_TABLES, after="4"))
    by = {s["number"]: s for s in found["sections"]}
    assert list(by) == [s[0] for s in cf.OTHER] and by["1"]["title"] == "Vision of the action"
    assert by["3.2"]["requirement"] == "conditional" and by["3.1"]["page_hint"] == "[max 6 pages]"
    tables = {t["number"]: t["requirement"] for t in found["tables"]}
    assert tables == {"4.1": "mandatory", "4.2": "conditional"}
    assert found["parse_confidence"] == 1.0


def test_too_little_structure_is_reported_not_crashed():
    found = read(cf.pdf([[(50, 700, 11, False, "Just a note without any numbered heading.")]]))
    assert found["sections"] == [] and found["parse_confidence"] == 0.0 and found["notes"]
