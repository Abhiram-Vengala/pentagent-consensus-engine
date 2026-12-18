"""The matching engine against the failures seen on a real draft, reproduced synthetically."""
from __future__ import annotations

import sys
from pathlib import Path

import compat_fixtures as cf

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from api.compat.match import match, out_of_order  # noqa: E402
from api.compat.template import structure  # noqa: E402
from api.documents.extract import extract  # noqa: E402


def blocks(*items):
    out = []
    for index, (number, text, extra) in enumerate(items):
        block = {"index": index, "type": "heading", "number": number, "text": text, "page": index + 1,
                 "level": number.count(".") + 1 if number else 9, "strength": "strong"}
        block.update(extra)
        out.append(block)
    return out


def section(number, title, **extra):
    return {"number": number, "title": title, "level": number.count(".") + 1, "optional": False, **extra}


SECTIONS = [section("1", "Excellence"), section("1.1", "Objectives and ambition"), section("2", "Impact")]


def test_stray_numbered_item_never_takes_a_section():
    found = match(SECTIONS, blocks(("1.1", "Objectives and ambition", {}), ("1", "Enhanced security", {}),
                                   ("2", "Impact", {})))
    assert not found[0]["matched"] and found[1]["matched"] and found[2]["matched"]


def test_real_heading_beats_a_later_repeat():
    found = match(SECTIONS, blocks(("1", "Excellence", {}), ("1.1", "Objectives and ambition", {}),
                                   ("1", "Excellence", {}), ("2", "Impact", {})))
    assert [s["draft_block"] for s in found] == [0, 1, 3] and out_of_order(found) == set()


def test_bracket_hints_and_prefixes():
    found = match([section("1.1", "Objectives and ambition"), section("2.2", "Measures to maximise impact")],
                  blocks(("1.1", "Objectives and ambition [e.g. 4 pages]", {}),
                         ("2.2", "Measures to maximise impact - Dissemination", {})))
    assert [(s["match_type"], s["confidence"]) for s in found] == [("exact", 1.0), ("prefix", 0.9)]


def test_number_only_needs_agreeing_neighbours_and_a_similar_title():
    middle = [section("1", "Excellence"), section("1.1", "Objectives and ambition"), section("2", "Impact")]
    found = match(middle, blocks(("1", "Excellence", {}), ("1.1", "Our objectives", {}), ("2", "Impact", {})))
    assert found[1]["match_type"] == "number_context" and found[1]["confidence"] == 0.5
    found = match(middle, blocks(("1", "Excellence", {}), ("1.1", "Glossary", {}), ("2", "Impact", {})))
    assert not found[1]["matched"]


def test_swapped_sections_are_still_found_and_flagged():
    found = match(SECTIONS, blocks(("2", "Impact", {}), ("1", "Excellence", {}),
                                   ("1.1", "Objectives and ambition", {})))
    assert all(s["matched"] for s in found) and out_of_order(found) == {"2"}


def test_manual_mapping_outranks_everything():
    found = match(SECTIONS, blocks(("1", "Excellence", {}), ("", "Our aims", {}), ("2", "Impact", {})),
                  {"1.1": 1, "2": None})
    assert found[1]["match_type"] == "manual" and found[1]["draft_block"] == 1
    assert found[2]["not_applicable"] and not found[2]["matched"]


def test_draft_with_all_the_traps():
    template = structure(extract(cf.template_docx(), "docx"))
    draft = extract(cf.presec_like(), "pdf")
    found = match(template["sections"], draft["blocks"])
    assert [s["number"] for s in found if not s["matched"]] == ["2.3"]
    assert out_of_order(found) == set()
    assert found[0]["draft_title"] == "Excellence" and found[0]["draft_page"] == 1


def test_a_contents_list_does_not_take_the_place_of_the_real_headings():
    items = [("1", "Excellence", {}), ("1.1", "Objectives and ambition", {}), ("2", "Impact", {})]
    found_blocks = blocks(*items, *items)
    for block in found_blocks[3:]:  # text follows only the real headings
        found_blocks.append({"index": block["index"] + 0.5, "type": "paragraph", "text": "word " * 40,
                             "page": block["page"]})
    found_blocks.sort(key=lambda b: b["index"])
    assert [s["draft_block"] for s in match(SECTIONS, found_blocks)] == [3, 4, 5]
