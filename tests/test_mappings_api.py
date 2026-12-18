"""Manual mapping: create, change, validate, origin check, and safe on an existing database."""
from __future__ import annotations

import sqlite3

import casi_fixtures as fx
from casi_helpers import app, application, upload
from docx import Document
import io


def renamed_draft() -> bytes:
    """The complete synthetic draft, with section 1.2 under a title of its own."""
    d = Document(io.BytesIO(fx.draft_docx()))
    for p in d.paragraphs:
        if p.text == "1.2 Methodology":
            p.text = "How we will work"
    out = io.BytesIO()
    d.save(out)
    return out.getvalue()


def test_choose_a_heading_then_clear_it(tmp_path):
    with app(tmp_path) as client:
        pid = application(client)
        doc = upload(client, pid, renamed_draft()).json()
        report = client.post(f"/api/proposals/{pid}/check").json()
        assert not next(s for s in report["sections"] if s["number"] == "1.2")["matched"]
        base = f"/api/proposals/{pid}/versions/{doc['id']}"
        headings = client.get(f"{base}/headings").json()
        mine = next(h for h in headings if h["title"] == "How we will work")
        put = lambda *items: client.put(f"{base}/mappings", json={"mappings": list(items)})
        after = put({"template_section": "1.2", "draft_block_index": mine["block"]}).json()
        section = next(s for s in after["sections"] if s["number"] == "1.2")
        assert section["match_type"] == "manual" and section["mapping"] == "user"
        assert not any(i["template_ref"] == "1.2" for i in after["issues"])
        again = client.post(f"/api/proposals/{pid}/check").json()  # kept on a new check
        assert next(s for s in again["sections"] if s["number"] == "1.2")["match_type"] == "manual"
        cleared = put({"template_section": "1.2", "draft_block_index": None}).json()
        assert not next(s for s in cleared["sections"] if s["number"] == "1.2")["matched"]


def test_bad_choices_and_foreign_origins_are_refused(tmp_path):
    with app(tmp_path) as client:
        pid = application(client)
        doc = upload(client, pid, renamed_draft()).json()
        url = f"/api/proposals/{pid}/versions/{doc['id']}/mappings"
        body = lambda **item: {"mappings": [{"template_section": "1.2", **item}]}
        assert client.put(url, json=body(draft_block_index=99999)).status_code == 400
        assert client.put(url, json={"mappings": [{"template_section": "9.9"}]}).status_code == 400
        assert client.put(url, json=body(not_applicable=True)).status_code == 400  # mandatory
        assert client.put(f"/api/proposals/{pid}/versions/doc_nope/mappings", json=body()).status_code == 404
        evil = client.put(url, json=body(), headers={"Origin": "https://evil.test"})
        assert evil.status_code == 403


def test_new_table_is_added_to_an_existing_database(tmp_path):
    with app(tmp_path) as client:
        pid = application(client)
    path = tmp_path / "casi.db"
    with sqlite3.connect(path) as con:
        con.execute("DROP TABLE compat_mappings")
    with app(tmp_path) as client:
        assert client.get(f"/api/proposals/{pid}/workspace").status_code == 200
    with sqlite3.connect(path) as con:
        assert con.execute("SELECT COUNT(*) FROM compat_mappings").fetchone() == (0,)
        assert con.execute("SELECT COUNT(*) FROM proposals").fetchone() == (1,)
