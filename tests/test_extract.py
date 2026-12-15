"""Reading uploads: content sniffing, structure, hostile and broken files."""
from __future__ import annotations

import io
import sys
import zipfile
from pathlib import Path

import casi_fixtures as fx
import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from api.documents import extract, upload  # noqa: E402
from api.errors import ApiError  # noqa: E402


def zipped(name: str) -> bytes:
    out = io.BytesIO()
    with zipfile.ZipFile(out, "w") as archive:
        archive.writestr(name, "x")
    return out.getvalue()


@pytest.mark.parametrize("data,name,code", [
    (b"", "a.docx", "empty_file"), (b"MZ\x90\x00 program", "a.docx", "wrong_type"),
    (zipped("readme.txt"), "a.docx", "wrong_type"), (b"PK\x03\x04 broken", "a.docx", "corrupt_file"),
    (b"%PDF-" + b"0" * upload.MAX_UPLOAD, "a.pdf", "too_large"), (b"plain text", "a.docx", "wrong_type")])
def test_bad_files_are_refused(data, name, code):
    with pytest.raises(ApiError) as error:
        upload.sniff(data, name)
    assert error.value.code == code


def test_file_names_cannot_leave_the_upload_folder(tmp_path):
    for name in ("../../etc/passwd", "..\\..\\x.docx", "C:\\Windows\\y.pdf", "...", ""):
        _, path = upload.store(tmp_path / "u", b"data", name)
        assert path.parent == tmp_path / "u"


def test_docx_and_pdf_structure():
    docx = extract.extract(fx.draft_docx(), "docx")
    headings = [(b["number"], b["text"]) for b in docx["blocks"] if b["type"] == "heading"]
    assert headings[:3] == [("1", "Excellence"), ("1.1", "Objectives and ambition"), ("1.2", "Methodology")]
    assert docx["stats"]["tables"] == 1
    pdf = extract.extract(fx.template_pdf(), "pdf")
    assert pdf["stats"]["pages"] == 1 and ("3.2" in [b["number"] for b in pdf["blocks"]])


def test_image_only_and_damaged_pdf_give_a_safe_message():
    with pytest.raises(ValueError, match="scan or an image-only"):
        extract.extract(fx.pdf([[]]), "pdf")
    with pytest.raises(ValueError, match="could not be read|no readable text"):
        extract.extract(b"%PDF-1.4 nonsense", "pdf")
