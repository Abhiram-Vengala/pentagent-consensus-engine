"""Layout-aware reading of PDF and DOCX drafts. All documents are synthetic."""
from __future__ import annotations

import io
import os
import sys
from pathlib import Path

import pytest
from docx import Document

import compat_fixtures as cf

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from api.documents.extract import extract  # noqa: E402
from api.documents.layout import table_label  # noqa: E402


@pytest.fixture(scope="module")
def draft():
    return extract(cf.presec_like(), "pdf")


def headings(found):
    return [(b["number"], b["text"]) for b in found["blocks"] if b["type"] == "heading"]


def test_run_in_headings_are_split(draft):
    assert ("1", "Excellence") in headings(draft) and ("2.1", "Project's pathways towards impact") in headings(draft)
    first = next(b for b in draft["blocks"] if b["type"] == "heading" and b["number"] == "1")
    assert first["run_in"] and first["raw_line"].startswith("1. Excellence: 1.a.")
    assert draft["stats"]["run_in_headings"] >= 2


def test_footnotes_headers_and_page_numbers_are_not_headings(draft):
    assert draft["stats"]["footnotes"] == 2 and draft["stats"]["headers_footers"] >= 2 * draft["stats"]["pages"]
    text = " ".join(t for _, t in headings(draft))
    assert "Seal of Excellence" not in text and "PRESEC-like" not in text


def test_list_item_in_body_text_is_not_a_heading(draft):
    assert not any("Secure and trusted chip" in t for _, t in headings(draft))


def test_glued_table_label_becomes_a_caption(draft):
    labels = [b["label"] for b in draft["blocks"] if b["type"] == "caption"]
    assert labels == ["3.1a", "3.1b", "3.1c", "3.1d", "3.1e", "3.1f"]


@pytest.mark.parametrize("text,label", [
    ("Table 3.1b: Work", "3.1b"), ("Table 3.1.b Work", "3.1b"), ("3.1b. Description", "3.1b"),
    ("3.1 b. Description", "3.1b"), ("GANTT Chart 3.1a", "3.1a"), ("Table 1.2.8. Relationship", "1.2.8"),
    ("Table 2: R&I", "2"), ("GANTT Chart", None)])
def test_table_labels(text, label):
    assert table_label(text) == label


def test_docx_uses_real_styles_and_captions():
    d = Document()
    d.add_heading("Excellence", level=1)
    d.add_paragraph("Table 3.1a: List of work packages")
    out = io.BytesIO()
    d.save(out)
    found = extract(out.getvalue(), "docx")
    assert found["blocks"][0]["strength"] == "strong" and found["blocks"][1]["label"] == "3.1a"


@pytest.mark.skipif(not os.environ.get("PRESEC_PDF"), reason="set PRESEC_PDF to the real draft to run")
def test_real_presec_draft_layout():
    found = extract(Path(os.environ["PRESEC_PDF"]).read_bytes(), "pdf")
    assert {("1", "Excellence"), ("2", "Impact"), ("3.1", "Work plan and resources")} <= set(headings(found))
    assert "3.1b" in [b.get("label") for b in found["blocks"]]
    assert not any("Seal of Excellence" in t for _, t in headings(found))
