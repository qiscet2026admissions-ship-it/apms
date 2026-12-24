"""What the in-app viewer shows for a stored file: a PDF, an image, text or the list of names in a ZIP."""

import struct
import zipfile
from pathlib import Path

from django.http import FileResponse, Http404

from . import conversion, services

OFFICE = {".doc", ".docx", ".ppt", ".pptx", ".xls", ".xlsx"}
OFFICE_STARTS = (b"PK", b"\xd0\xcf\x11\xe0", b"{\\rtf")  # new formats, old ones, and the RTF that Word saves as .doc
IMAGES = {".jpg", ".jpeg", ".png", ".webp"}
TEXT = set(
    ".txt .md .csv .tsv .log .json .xml .yaml .yml .toml .ini .cfg .conf .sql .html .htm .css .scss .svg .js .mjs .jsx "
    ".ts .tsx .vue .py .ipynb .java .kt .c .h .cpp .hpp .cc .cs .go .rs .rb .php .pl .r .m .swift .dart .scala .sh "
    ".bat .ps1 .ino .v .vhd .vhdl .asm .s .tex .bib .gradle .properties".split()
)
TEXT_BYTES = 1024 * 1024
ZIP_ENTRIES = 1000
ZIP_DIRECTORY_BYTES = 5 * 1024 * 1024  # the whole list is read to show any of it

UNSUPPORTED = "This file type can't be previewed."
UNREADABLE = "This file can't be previewed. It may be damaged or password-protected."


def _extension(record):
    return Path(record.original_file_name).suffix.lower()


def _failed(message):
    return {"state": "failed", "message": message}


def _path(record):
    path = services.absolute(record)
    if not path.is_file():
        raise Http404("File not found.")
    return path


def _starts(path, size=1024):
    with open(path, "rb") as f:
        return f.read(size)


def _image_type(head):
    if head.startswith(b"\x89PNG\r\n\x1a\n"):
        return "image/png"
    if head.startswith(b"\xff\xd8\xff"):
        return "image/jpeg"
    if head[:4] == b"RIFF" and head[8:12] == b"WEBP":
        return "image/webp"
    return ""


def describe(record):
    """{"state": "ready" | "preparing" | "failed"}, with the kind when ready and a message when failed.

    The extension picks the kind and the contents must agree: browsers often send a wrong type with an upload.
    """
    extension, path = _extension(record), _path(record)
    if extension == ".pdf":
        return {"state": "ready", "kind": "pdf"} if b"%PDF-" in _starts(path) else _failed(UNREADABLE)
    if extension in IMAGES:
        return {"state": "ready", "kind": "image"} if _image_type(_starts(path)) else _failed(UNREADABLE)
    if extension in OFFICE:
        if not _starts(path).startswith(OFFICE_STARTS):
            return _failed(UNREADABLE)
        state, message = conversion.request(record, path, extension)
        if state == conversion.READY:
            return {"state": "ready", "kind": "pdf"}
        return _failed(message) if state == conversion.FAILED else {"state": "preparing"}
    if extension == ".zip":
        return _zip(path)
    if extension in TEXT:
        return _text(path)
    return _failed(UNSUPPORTED)


def _text(path):
    data = _starts(path, TEXT_BYTES + 1)
    cut, data = len(data) > TEXT_BYTES, data[:TEXT_BYTES]
    if data.startswith((b"\xff\xfe", b"\xfe\xff")):
        text = data.decode("utf-16", errors="replace")
    elif b"\0" in data:
        return _failed(UNREADABLE)
    else:
        try:
            text = data.decode("utf-8-sig")
        except UnicodeDecodeError as error:
            # Either the cut fell inside a character, or an older Windows editor saved the file.
            split = cut and error.start >= len(data) - 3
            text = data[: error.start].decode("utf-8-sig") if split else data.decode("cp1252", errors="replace")
    return {"state": "ready", "kind": "text", "text": text, "cut": cut}


def _zip_directory_size(path):
    """Bytes taken by the archive's list of names, from its closing record; None when there is none."""
    size = path.stat().st_size
    with open(path, "rb") as f:
        f.seek(max(0, size - 65557))
        tail = f.read()
    at = tail.rfind(b"PK\x05\x06")
    return struct.unpack_from("<L", tail, at + 12)[0] if 0 <= at <= len(tail) - 22 else None


def _zip(path):
    directory = _zip_directory_size(path)
    if directory is not None and directory > ZIP_DIRECTORY_BYTES:
        return _failed("This archive has too many files to list.")
    try:
        with zipfile.ZipFile(path) as archive:
            files = [entry for entry in archive.infolist() if not entry.is_dir()]
    except (zipfile.BadZipFile, NotImplementedError, UnicodeDecodeError):
        return _failed(UNREADABLE)
    entries = [{"name": entry.filename, "size": entry.file_size} for entry in files[:ZIP_ENTRIES]]
    return {"state": "ready", "kind": "zip", "entries": entries, "total": len(files)}


def content_response(record):
    """The bytes behind a ready PDF or image."""
    extension = _extension(record)
    if extension in OFFICE:
        path, content_type = conversion.stored(record, extension), "application/pdf"
        if path is None:
            raise Http404("No preview is ready.")
    else:
        path = _path(record)
        head = _starts(path)
        content_type = "application/pdf" if extension == ".pdf" and b"%PDF-" in head else ""
        if extension in IMAGES:
            content_type = _image_type(head)
        if not content_type:
            raise Http404("This file has no preview.")
    response = FileResponse(open(path, "rb"), content_type=content_type)
    response["X-Content-Type-Options"] = "nosniff"
    response["Cache-Control"] = "private, no-store"  # the next opening asks for permission again
    response["Content-Security-Policy"] = "sandbox; default-src 'none'"
    return response
