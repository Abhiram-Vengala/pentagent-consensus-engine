"""Accept only what really is a DOCX, PDF or plain-text file. Contents are never logged."""
from __future__ import annotations

import hashlib
import io
import re
import zipfile
from pathlib import Path

from ..errors import ApiError

MAX_UPLOAD = 25 * 1024 * 1024
MAX_UNZIPPED = 200 * 1024 * 1024
MIME = {"pdf": "application/pdf", "txt": "text/plain",
        "docx": "application/vnd.openxmlformats-officedocument.wordprocessingml.document",
        "xlsx": "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"}


def safe_name(name: str) -> str:
    base = re.split(r"[\\/]", name or "")[-1]
    base = re.sub(r"[^A-Za-z0-9._-]+", "_", base).strip("._")
    return base[-100:] or "document"


def sniff(data: bytes, filename: str) -> str:
    """'pdf', 'docx' or 'txt', decided by content. The extension only matters for plain text."""
    if not data:
        raise ApiError(400, "empty_file", "The file is empty.")
    if len(data) > MAX_UPLOAD:
        raise ApiError(413, "too_large", "The file is larger than 25 MB.")
    if data[:5] == b"%PDF-":
        return "pdf"
    if data[:4] == b"PK\x03\x04":
        try:
            with zipfile.ZipFile(io.BytesIO(data)) as archive:
                names = archive.namelist()
                if sum(i.file_size for i in archive.infolist()) > MAX_UNZIPPED:
                    raise ApiError(400, "unsafe_file", "The file expands to more than 200 MB.")
        except zipfile.BadZipFile:
            raise ApiError(400, "corrupt_file", "The DOCX file is damaged (not a readable zip).")
        if "word/document.xml" not in names:
            raise ApiError(400, "wrong_type", "This is a zip file, not a Word (.docx) document.")
        return "docx"
    if Path(filename.lower()).suffix in (".txt", ".md"):
        try:
            data.decode("utf-8")
            return "txt"
        except UnicodeDecodeError:
            pass
    raise ApiError(400, "wrong_type", "Upload a .docx or .pdf file.")


def sniff_table(data: bytes, filename: str) -> str:
    """For a budget table only: Excel as well as PDF or Word. The file is stored, never read."""
    if data[:4] == b"PK\x03\x04" and len(data) <= MAX_UPLOAD:
        try:
            with zipfile.ZipFile(io.BytesIO(data)) as archive:
                if "xl/workbook.xml" in archive.namelist():
                    return "xlsx"
        except zipfile.BadZipFile:
            pass
    kind = sniff(data, filename)
    if kind == "txt":
        raise ApiError(400, "wrong_type", "Upload the budget table as an Excel, PDF or Word file.")
    return kind


def store(folder: Path, data: bytes, filename: str) -> tuple[str, Path]:
    sha = hashlib.sha256(data).hexdigest()
    folder.mkdir(parents=True, exist_ok=True)
    path = folder / f"{sha[:16]}__{safe_name(filename)}"  # short prefix keeps Windows paths short
    path.write_bytes(data)
    return sha, path
