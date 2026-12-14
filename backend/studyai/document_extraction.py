"""Multi-format document text extraction for course uploads.

Supported inputs (detected by magic bytes first, extension second):
PDF (handled by views, which owns the column-aware extractor), DOCX, PPTX,
XLSX, ODT, ODS, ODP, TXT, Markdown, CSV and images (OCR).

Office/OpenDocument formats are ZIP containers of XML, so they are parsed
with the standard library only — no fragile binary dependencies. Extracted
units (pages, slides, sheets, heading sections) are joined with form-feed
(``\\f``) separators so citation metadata can report the exact unit a
passage came from (see ``global_tutor._source_meta``).

Every failure raises :class:`DocumentError` with a stable machine-readable
``code``; user-facing localized wording is produced by the frontend from
the code, never from this module's messages (kept in English for logs).
"""

import csv
import io
import os
import re
import shutil
import subprocess
import tempfile
import zipfile
import xml.etree.ElementTree as ET

MAX_FILE_BYTES = 20 * 1024 * 1024
MAX_EXTRACTED_CHARS = 1_000_000
MAX_UNITS = 500
MAX_UNCOMPRESSED_BYTES = 100 * 1024 * 1024

# format id -> (extensions, display label)
FORMATS = {
    "pdf": ((".pdf",), "PDF"),
    "docx": ((".docx",), "Word (.docx)"),
    "pptx": ((".pptx",), "PowerPoint (.pptx)"),
    "xlsx": ((".xlsx",), "Excel (.xlsx)"),
    "odt": ((".odt",), "OpenDocument Text (.odt)"),
    "ods": ((".ods",), "OpenDocument Spreadsheet (.ods)"),
    "odp": ((".odp",), "OpenDocument Presentation (.odp)"),
    "txt": ((".txt",), "Text (.txt)"),
    "markdown": ((".md", ".markdown"), "Markdown (.md)"),
    "csv": ((".csv",), "CSV (.csv)"),
    "image": ((".png", ".jpg", ".jpeg", ".gif", ".webp", ".bmp", ".tif", ".tiff"),
              "Image (PNG, JPG, GIF, WebP, BMP, TIFF)"),
    # Legacy binary Office formats (OLE containers), parsed by dedicated
    # extractors below (piece-table / record-walk / xlrd BIFF reader).
    "doc": ((".doc",), "Word (.doc)"),
    "ppt": ((".ppt",), "PowerPoint (.ppt)"),
    "xls": ((".xls",), "Excel (.xls)"),
    "tsv": ((".tsv",), "TSV (.tsv)"),
}
_EXT_TO_FORMAT = {ext: fmt for fmt, (exts, _label) in FORMATS.items() for ext in exts}
SUPPORTED_EXTENSIONS = sorted(_EXT_TO_FORMAT)
SUPPORTED_LABELS = ", ".join(FORMATS[f][1] for f in
                             ("pdf", "docx", "doc", "pptx", "ppt", "xlsx", "xls",
                              "odt", "ods", "odp", "txt", "markdown", "csv", "tsv", "image"))


class DocumentError(Exception):
    """Extraction failure with a stable code for localized user messages."""

    def __init__(self, code, message, details=None):
        super().__init__(message)
        self.code = code
        self.message = message
        self.details = details or {}


def supported_details():
    return {
        "formats": SUPPORTED_LABELS,
        "extensions": ", ".join(SUPPORTED_EXTENSIONS),
        "max_file_mb": MAX_FILE_BYTES // (1024 * 1024),
        "max_chars": MAX_EXTRACTED_CHARS,
        "max_units": MAX_UNITS,
    }


def _unsupported(message="This file type is not supported."):
    return DocumentError("unsupported_format", message, supported_details())


# --------------------------------------------------------------------------
# Format detection (magic bytes win over the filename extension)
# --------------------------------------------------------------------------

def detect_format(data, filename=""):
    """Return the format id for ``data`` or raise :class:`DocumentError`."""
    ext = os.path.splitext(filename or "")[1].lower()
    by_ext = _EXT_TO_FORMAT.get(ext)
    head = data[:8]
    if head.startswith(b"%PDF-"):
        return "pdf"
    if head.startswith(b"PK\x03\x04") or head.startswith(b"PK\x05\x06"):
        if by_ext in ("docx", "pptx", "xlsx", "odt", "ods", "odp"):
            return by_ext
        if ext == ".pdf" or by_ext is not None:
            raise DocumentError(
                "corrupted_document",
                "The file content does not match its extension or is damaged.")
        raise _unsupported("This ZIP-based file type is not supported.")
    if head.startswith(b"\xd0\xcf\x11\xe0"):
        # Legacy binary Office (doc/xls/ppt) or an encrypted Office file;
        # the extractors distinguish them via the OLE stream directory.
        if ext in (".doc", ".ppt", ".xls"):
            return _EXT_TO_FORMAT[ext]
        if by_ext is not None:
            raise DocumentError(
                "corrupted_document",
                "The file content does not match its extension or is damaged.")
        raise _unsupported("This file type is not supported.")
    if (head.startswith(b"\x89PNG\r\n\x1a\n") or head.startswith(b"\xff\xd8\xff")
            or head.startswith((b"GIF87a", b"GIF89a")) or head[:4] == b"RIFF"
            and head[8:12] == b"WEBP" or head.startswith(b"BM")
            or head.startswith((b"II*\x00", b"MM\x00*"))):
        return "image"
    if by_ext in ("txt", "markdown", "csv", "tsv"):
        return by_ext
    if by_ext == "pdf":
        raise DocumentError("corrupted_document", "This PDF file is damaged or not a real PDF.")
    if by_ext in ("docx", "pptx", "xlsx", "odt", "ods", "odp"):
        raise DocumentError(
            "corrupted_document",
            "The file content does not match its extension or is damaged.")
    if by_ext == "image":
        raise DocumentError("corrupted_document", "This image file is damaged or not a real image.")
    raise _unsupported()


# --------------------------------------------------------------------------
# OCR (system Tesseract preferred, RapidOCR fallback, both optional)
# --------------------------------------------------------------------------

def ocr_available():
    if shutil.which(os.environ.get("TESSERACT_CMD") or "tesseract"):
        return True
    try:
        import rapidocr_onnxruntime  # noqa: F401
        return True
    except Exception:
        return False


_TESS_LANG_CACHE = None


def _tesseract_auto_langs(binary):
    """Available.eng/fra/ara intersection, cached; '' if binary unusable."""
    global _TESS_LANG_CACHE
    if _TESS_LANG_CACHE is not None:
        return _TESS_LANG_CACHE
    found = ""
    try:
        out = subprocess.run([binary, "--list-langs"], capture_output=True,
                             text=True, timeout=20, check=False)
        available = {ln.strip() for ln in out.stdout.splitlines()[1:] if ln.strip()}
        found = "+".join(ln for ln in ("eng", "fra", "ara") if ln in available)
    except (OSError, subprocess.SubprocessError):
        found = ""
    _TESS_LANG_CACHE = found
    return found


def _ocr_with_tesseract(image_path, langs=None):
    binary = os.environ.get("TESSERACT_CMD") or shutil.which("tesseract")
    if not binary:
        return None
    if not langs:
        # No caller-specified language: let Tesseract use every installed
        # language among eng/fra/ara so Arabic/French scans also work.
        langs = _tesseract_auto_langs(binary) or None
    # tesseract CLI: options (e.g. -l) come AFTER the output target.
    cmd = [binary, image_path, "stdout"]
    if langs:
        cmd += ["-l", langs]
    cmd += ["--psm", "3"]
    try:
        out = subprocess.run(cmd, capture_output=True, timeout=180, check=False)
    except (OSError, subprocess.SubprocessError):
        return None
    if out.returncode != 0:
        return None
    return out.stdout.decode("utf-8", "ignore")


def _ocr_with_rapidocr(image_path):
    """OCR via RapidOCR in an isolated child process (see ocr_subprocess).

    In-process engines peak above Render Free's 512 MiB container limit
    and previously OOM-killed the whole web+worker container, restarting
    extraction from page 0 in a loop (2026-12-14 production incident).
    `OCR_RAPIDOCR_INPROCESS=1` opts back into in-process execution.
    """
    if os.environ.get("OCR_RAPIDOCR_INPROCESS") == "1":
        try:
            from rapidocr_onnxruntime import RapidOCR
        except Exception:
            return None
        try:
            result, _elapsed = RapidOCR()(image_path)
        except Exception:
            return None
        if not result:
            return ""
        return "\n".join(str(item[1]) for item in result if len(item) >= 2)
    try:
        import sys as _sys
        from pathlib import Path as _Path

        backend_dir = str(_Path(__file__).resolve().parent.parent)
        env = dict(os.environ)
        env["PYTHONPATH"] = backend_dir + os.pathsep + env.get("PYTHONPATH", "")
        for var in ("OMP_NUM_THREADS", "OPENBLAS_NUM_THREADS", "MKL_NUM_THREADS"):
            env.setdefault(var, "1")
        out = subprocess.run(
            [_sys.executable, "-m", "studyai.ocr_subprocess", image_path],
            capture_output=True, text=True, timeout=300, env=env)
    except Exception:
        return None
    if out.returncode != 0:
        return None
    return out.stdout


def ocr_image_file(image_path, langs=None):
    """OCR one image file. Returns text, or raises DocumentError."""
    text = _ocr_with_tesseract(image_path, langs)
    if not text:
        text = _ocr_with_rapidocr(image_path)
    if text is None:
        raise DocumentError(
            "ocr_unavailable",
            "No OCR engine is available on the server to read this image.",
            supported_details())
    return text.strip()


def ocr_image_bytes(data, langs=None):
    suffix = ".png"
    with tempfile.NamedTemporaryFile(suffix=suffix, delete=False) as handle:
        handle.write(data)
        path = handle.name
    try:
        return ocr_image_file(path, langs)
    finally:
        try:
            os.unlink(path)
        except OSError:
            pass


# --------------------------------------------------------------------------
# Shared helpers
# --------------------------------------------------------------------------

def _join_units(units):
    units = [u.strip("\n") for u in units]
    while units and not units[0].strip():
        units.pop(0)
    while units and not units[-1].strip():
        units.pop()
    text = "\f".join(units)
    if len(text) > MAX_EXTRACTED_CHARS:
        raise DocumentError(
            "document_too_large",
            f"Extracted text exceeds {MAX_EXTRACTED_CHARS:,} characters.",
            supported_details())
    if len(units) > MAX_UNITS:
        raise DocumentError(
            "document_too_large",
            f"Document exceeds {MAX_UNITS} pages/slides/sheets.",
            supported_details())
    return text


def _finish(text, format_id, unit_kind):
    if len(text) > MAX_EXTRACTED_CHARS:
        raise DocumentError(
            "document_too_large",
            f"Extracted text exceeds {MAX_EXTRACTED_CHARS:,} characters.",
            supported_details())
    if not text.strip():
        raise DocumentError("empty_document", "No readable text could be found in this document.")
    return {"text": text, "format": format_id, "unit_kind": unit_kind, "needs_ocr": False}


def _decode_text(data):
    for encoding in ("utf-8-sig", "utf-8", "latin-1"):
        try:
            text = data.decode(encoding)
            break
        except UnicodeDecodeError:
            continue
    else:  # pragma: no cover - latin-1 never fails
        text = data.decode("latin-1", "ignore")
    # Binary garbage masquerading as text: many control characters.
    if text:
        controls = sum(1 for ch in text[:4000] if ord(ch) < 9 or 13 < ord(ch) < 32)
        if controls / min(len(text), 4000) > 0.05:
            raise DocumentError("corrupted_document", "This text file appears to be binary data.")
    return text


def _open_zip(data):
    try:
        archive = zipfile.ZipFile(io.BytesIO(data))
    except zipfile.BadZipFile as exc:
        raise DocumentError("corrupted_document", "This file is a damaged archive.") from exc
    infos = archive.infolist()
    if any(info.flag_bits & 0x1 for info in infos):
        raise DocumentError(
            "protected_document", "This file is password-protected and cannot be opened.")
    total = sum(info.file_size for info in infos)
    if total > MAX_UNCOMPRESSED_BYTES:
        raise DocumentError(
            "document_too_large", "The unpacked document is too large.", supported_details())
    return archive


def _xml_from_zip(archive, name):
    try:
        raw = archive.read(name)
    except KeyError:
        return None
    except (zipfile.BadZipFile, RuntimeError, OSError) as exc:
        raise DocumentError("corrupted_document", f"Missing or damaged part: {name}") from exc
    try:
        return ET.fromstring(raw)
    except ET.ParseError as exc:
        raise DocumentError("corrupted_document", f"Unreadable XML part: {name}") from exc


def _local(tag):
    return tag.rsplit("}", 1)[-1]


def _all_text(elem):
    return "".join(node.text or "" for node in elem.iter() if _local(node.tag) == "t")


# --------------------------------------------------------------------------
# Text / Markdown / CSV
# --------------------------------------------------------------------------

def _extract_txt(data):
    return _finish(_decode_text(data), "txt", "section")


def _extract_markdown(data):
    text = _decode_text(data)
    units, current = [], []
    for line in text.splitlines():
        if re.match(r"^#{1,2}\s+", line) and current:
            units.append("\n".join(current))
            current = [re.sub(r"^#{1,6}\s+", "", line).strip()]
        else:
            current.append(re.sub(r"^#{1,6}\s+", "", line) if line.startswith("#") else line)
    units.append("\n".join(current))
    return _finish(_join_units(units), "markdown", "section")


def _extract_csv(data, fmt="csv", fixed_delimiter=None):
    text = _decode_text(data)
    sample = text[:4096]
    if fixed_delimiter:
        delimiter = fixed_delimiter
    else:
        try:
            dialect = csv.Sniffer().sniff(sample, delimiters=",;\t|")
            delimiter = dialect.delimiter
        except csv.Error:
            delimiter = ";" if sample.count(";") > sample.count(",") else ","
    rows = []
    for row in csv.reader(io.StringIO(text), delimiter=delimiter):
        if any(cell.strip() for cell in row):
            rows.append(" | ".join(cell.strip() for cell in row))
    return _finish(_join_units(["\n".join(rows)]), fmt, "sheet")


def _extract_tsv(data):
    return _extract_csv(data, fmt="tsv", fixed_delimiter="\t")


# --------------------------------------------------------------------------
# OOXML: DOCX / PPTX / XLSX
# --------------------------------------------------------------------------

_W_NS = "{http://schemas.openxmlformats.org/wordprocessingml/2006/main}"


def _extract_docx(data):
    archive = _open_zip(data)
    root = _xml_from_zip(archive, "word/document.xml")
    if root is None:
        raise DocumentError("corrupted_document", "Missing word/document.xml in this Word file.")
    body = root.find(f"{_W_NS}body")
    if body is None:
        raise DocumentError("corrupted_document", "Empty Word document body.")
    units, current = [], []
    for child in body:
        kind = _local(child.tag)
        if kind == "p":
            style_el = child.find(f".//{_W_NS}pStyle")
            style = (style_el.get(f"{_W_NS}val") or "") if style_el is not None else ""
            text = "".join(n.text or "" for n in child.iter() if _local(n.tag) == "t").strip()
            if not text:
                continue
            if re.match(r"(Title|Heading[12])", style) and current:
                units.append("\n".join(current))
                current = [text]
            else:
                current.append(text)
        elif kind == "tbl":
            for row in child.iter(f"{_W_NS}tr"):
                cells = []
                for cell in row.findall(f"{_W_NS}tc"):
                    parts = []
                    for p in cell.iter(f"{_W_NS}p"):
                        t = "".join(n.text or "" for n in p.iter() if _local(n.tag) == "t").strip()
                        if t:
                            parts.append(t)
                    cells.append(" ".join(parts))
                if any(cells):
                    current.append(" | ".join(cells))
    units.append("\n".join(current))
    return _finish(_join_units(units), "docx", "section")


_A_NS = "{http://schemas.openxmlformats.org/drawingml/2006/main}"


def _extract_pptx(data):
    archive = _open_zip(data)
    names = [n for n in archive.namelist()
             if re.fullmatch(r"ppt/slides/slide\d+\.xml", n)]
    if not names:
        raise DocumentError("corrupted_document", "No slides found in this PowerPoint file.")
    names.sort(key=lambda n: int(re.search(r"slide(\d+)", n).group(1)))
    units = []
    for name in names:
        root = _xml_from_zip(archive, name)
        lines = []
        for para in root.iter(f"{_A_NS}p"):
            text = "".join(n.text or "" for n in para.iter() if _local(n.tag) == "t").strip()
            if text:
                lines.append(text)
        units.append("\n".join(lines))
    return _finish(_join_units(units), "pptx", "slide")


def _xlsx_shared_strings(archive):
    root = _xml_from_zip(archive, "xl/sharedStrings.xml")
    if root is None:
        return []
    strings = []
    for si in root:
        strings.append("".join(n.text or "" for n in si.iter() if _local(n.tag) == "t"))
    return strings


def _xlsx_sheets(archive):
    workbook = _xml_from_zip(archive, "xl/workbook.xml")
    rels = _xml_from_zip(archive, "xl/_rels/workbook.xml.rels")
    if workbook is None:
        # Fallback: every worksheet part in numeric order.
        names = sorted(
            (n for n in archive.namelist() if re.fullmatch(r"xl/worksheets/sheet\d+\.xml", n)),
            key=lambda n: int(re.search(r"sheet(\d+)", n).group(1)))
        return [(f"Sheet {i + 1}", n) for i, n in enumerate(names)]
    rel_map = {}
    if rels is not None:
        for rel in rels:
            rel_map[rel.get("Id")] = rel.get("Target") or ""
    sheets = []
    sheets_el = workbook.find("{http://schemas.openxmlformats.org/spreadsheetml/2006/main}sheets")
    if sheets_el is None:
        return sheets
    rid_attr = "{http://schemas.openxmlformats.org/officeDocument/2006/relationships}id"
    for sheet in sheets_el:
        target = rel_map.get(sheet.get(rid_attr), "")
        if target and not target.startswith("xl/"):
            target = "xl/" + target.lstrip("/")
        sheets.append((sheet.get("name") or "Sheet", target))
    return sheets


def _extract_xlsx(data):
    archive = _open_zip(data)
    shared = _xlsx_shared_strings(archive)
    units = []
    for sheet_name, path in _xlsx_sheets(archive):
        if not path:
            continue
        root = _xml_from_zip(archive, path)
        if root is None:
            continue
        lines = []
        for row in root.iter():
            if _local(row.tag) != "row":
                continue
            cells = []
            for cell in row:
                if _local(cell.tag) != "c":
                    continue
                ref = cell.get("r") or ""
                cell_type = cell.get("t")
                value_el = cell.find("{http://schemas.openxmlformats.org/spreadsheetml/2006/main}v")
                inline_el = cell.find("{http://schemas.openxmlformats.org/spreadsheetml/2006/main}is")
                if inline_el is not None:
                    value = "".join(n.text or "" for n in inline_el.iter() if _local(n.tag) == "t")
                elif value_el is None or value_el.text is None:
                    continue
                elif cell_type == "s":
                    try:
                        value = shared[int(value_el.text)]
                    except (ValueError, IndexError):
                        continue
                elif cell_type == "b":
                    value = "TRUE" if value_el.text == "1" else "FALSE"
                else:
                    value = value_el.text
                value = str(value).strip()
                if value:
                    cells.append(f"{ref}: {value}" if ref else value)
            if cells:
                lines.append(" | ".join(cells))
        if lines:
            # Sheet name rides on the first data row so line numbers in
            # stored text match spreadsheet row numbers for citations.
            lines[0] = f"[{sheet_name}] " + lines[0]
        units.append("\n".join(lines))
    return _finish(_join_units(units), "xlsx", "sheet")


# --------------------------------------------------------------------------
# OpenDocument: ODT / ODS / ODP
# --------------------------------------------------------------------------

def _od_text(elem):
    # ODF carries real text as element text/tails (spans included), not in
    # dedicated text nodes; itertext walks them in document order.
    return " ".join("".join(elem.itertext()).split())


def _extract_odt(data):
    archive = _open_zip(data)
    root = _xml_from_zip(archive, "content.xml")
    if root is None:
        raise DocumentError("corrupted_document", "Missing content.xml in this OpenDocument file.")
    # office:text (local name "text") holds the document body. Other
    # elements also use the "text" local name (text:h, text:p, ...), so
    # prefer the direct child of office:body when present.
    office_text = None
    for el in root.iter():
        if _local(el.tag) == "body":
            for child in el:
                if _local(child.tag) == "text":
                    office_text = child
                    break
            break
    units, current = [], []

    def walk(elem, depth=0):
        name = _local(elem.tag)
        if name == "h":
            text = _od_text(elem)
            if text:
                if current:
                    units.append("\n".join(current))
                    current.clear()
                current.append(text)
            return
        if name == "p":
            text = _od_text(elem)
            if text:
                current.append(text)
            return
        if name == "table":
            for row in elem.iter():
                if _local(row.tag) == "table-row":
                    cells = [_od_text(c) for c in row if _local(c.tag) == "table-cell"]
                    if any(cells):
                        current.append(" | ".join(cells))
            return
        for child in elem:
            walk(child, depth + 1)

    walk(office_text if office_text is not None else root)
    units.append("\n".join(current))
    return _finish(_join_units(units), "odt", "section")


def _extract_ods(data):
    archive = _open_zip(data)
    root = _xml_from_zip(archive, "content.xml")
    if root is None:
        raise DocumentError("corrupted_document", "Missing content.xml in this spreadsheet.")
    units = []
    for table in root.iter():
        if _local(table.tag) != "table":
            continue
        lines = []
        sheet_name = table.get('{urn:oasis:names:tc:opendocument:xmlns:table:1.0}name') or 'Sheet'
        for row in table:
            if _local(row.tag) != "table-row":
                continue
            cells = []
            for cell in row:
                if _local(cell.tag) != "table-cell":
                    continue
                repeated = int(cell.get("{urn:oasis:names:tc:opendocument:xmlns:table:1.0}number-columns-repeated") or 1)
                text = _od_text(cell)
                cells.extend([text] * min(repeated, 1) if text else [""])
                if repeated > 1 and not text:
                    cells.pop()
            # trim trailing empty cells
            while cells and not cells[-1]:
                cells.pop()
            if any(cells):
                lines.append(" | ".join(cells))
        if lines:
            lines[0] = f"[{sheet_name}] " + lines[0]
        units.append("\n".join(lines))
    return _finish(_join_units(units), "ods", "sheet")


def _extract_odp(data):
    archive = _open_zip(data)
    root = _xml_from_zip(archive, "content.xml")
    if root is None:
        raise DocumentError("corrupted_document", "Missing content.xml in this presentation.")
    units = []
    for page in root.iter():
        if _local(page.tag) != "page":
            continue
        lines = []
        for el in page.iter():
            if _local(el.tag) == "p":
                text = _od_text(el)
                if text:
                    lines.append(text)
        units.append("\n".join(lines))
    return _finish(_join_units(units), "odp", "slide")


# --------------------------------------------------------------------------
# Legacy binary Office: DOC (piece table), PPT (record walk), XLS (xlrd)
# --------------------------------------------------------------------------

def _open_ole(data):
    try:
        import olefile
    except ImportError as exc:  # pragma: no cover - declared dependency
        raise DocumentError(
            "corrupted_document", "Legacy Office support is unavailable on the server.") from exc
    try:
        ole = olefile.OleFileIO(io.BytesIO(data))
    except Exception as exc:
        raise DocumentError("corrupted_document", "This file is a damaged OLE document.") from exc
    names = ["/".join(parts) for parts in ole.listdir(streams=True, storages=False)]
    if any("EncryptionInfo" in n for n in names):
        ole.close()
        raise DocumentError(
            "protected_document", "This file is password-protected and cannot be opened.")
    return ole


def _doc_clean(text):
    text = text.replace("\x07", "\n").replace("\r", "\n")
    return "".join(ch for ch in text if ch in "\n\t" or ord(ch) >= 32)


def _extract_doc(data):
    """Legacy Word .doc: locate the PlcPcd piece table in the table stream
    and decode each piece (cp1252-compressed or UTF-16LE), validated on
    real-world documents. Candidates are scored by printable ratio and by
    total length against the FIB fcMin/fcMac text range."""
    import struct

    ole = _open_ole(data)
    try:
        if not ole.exists("WordDocument"):
            raise DocumentError("corrupted_document", "Missing WordDocument stream.")
        word = ole.openstream("WordDocument").read()
        table = None
        for stream_name in ("1Table", "0Table"):
            if ole.exists(stream_name):
                table = ole.openstream(stream_name).read()
                break
        if table is None:
            raise DocumentError("corrupted_document", "Missing document table stream.")
    finally:
        ole.close()
    if len(word) < 32 or struct.unpack_from("<H", word, 0)[0] != 0xA5EC:
        raise DocumentError("corrupted_document", "This is not a readable Word document.")
    fc_min, fc_mac = struct.unpack_from("<II", word, 24)
    expected_chars = max(0, fc_mac - fc_min)

    def decode_candidate(acp, pcd_base):
        pieces = []
        for i in range(len(acp) - 1):
            chars = acp[i + 1] - acp[i]
            if chars <= 0:
                pieces.append("")
                continue
            raw = struct.unpack_from("<I", table, pcd_base + i * 8 + 2)[0]
            if raw & 0x40000000:
                fc = (raw & 0x3FFFFFFF) // 2
                pieces.append(word[fc:fc + chars].decode("cp1252", "replace"))
            else:
                fc = raw & 0x3FFFFFFF
                pieces.append(word[fc:fc + chars * 2].decode("utf-16le", "replace"))
        return "".join(pieces)

    best = None
    for i in range(len(table) - 5):
        if table[i] != 0x02:  # PlcPcd entry type
            continue
        cb = struct.unpack_from("<I", table, i + 1)[0]
        if cb < 16 or (cb - 4) % 12 or i + 5 + cb > len(table):
            continue
        n_pieces = (cb - 4) // 12
        if n_pieces < 1 or n_pieces > 1000:
            continue
        acp = struct.unpack_from("<%di" % (n_pieces + 1), table, i + 5)
        if acp[0] != 0 or any(acp[j] > acp[j + 1] for j in range(n_pieces)):
            continue
        try:
            decoded = decode_candidate(acp, i + 5 + 4 * (n_pieces + 1))
        except Exception:
            continue
        if not decoded.strip():
            continue
        printable = sum(1 for ch in decoded
                        if ch in "\n\t\r" or ord(ch) >= 32) / len(decoded)
        score = printable * 1000 - abs(len(decoded) - expected_chars) / 100.0
        if best is None or score > best[0]:
            best = (score, decoded)
    if best is None:
        raise DocumentError("corrupted_document", "No readable text pieces found in this Word document.")
    return _finish(_doc_clean(best[1]), "doc", "section")


def _ppt_atom_text(body):
    # TextCharsAtom bodies are nominally UTF-16LE, but some generators
    # store plain bytes; detect by the zero-byte pattern on odd offsets.
    if len(body) >= 4:
        odd_zeros = sum(1 for k in range(1, len(body), 2) if body[k] == 0)
        if odd_zeros / max(1, len(body) // 2) > 0.3:
            return body.decode("utf-16le", "replace")
    return body.decode("cp1252", "replace")


def _extract_ppt(data):
    """Legacy PowerPoint .ppt: walk records; containers have version
    nibble 0xF in the first header word. Text atoms (4008/4009) found
    inside Slide containers (1006) form one unit per slide."""
    import struct

    ole = _open_ole(data)
    try:
        if not ole.exists("PowerPoint Document"):
            raise DocumentError("corrupted_document", "Missing PowerPoint Document stream.")
        data_stream = ole.openstream("PowerPoint Document").read()
    finally:
        ole.close()

    def walk(off, end):
        while off + 8 <= end:
            ver, rtype, rlen = struct.unpack_from("<HHI", data_stream, off)
            body_start, body_end = off + 8, off + 8 + rlen
            if body_end > end or rlen < 0:
                return
            yield ver, rtype, body_start, rlen
            if (ver & 0xF) == 0xF:
                yield from walk(body_start, body_end)
            off = body_end

    slides, current = [], None
    orphan = []
    for ver, rtype, body_start, rlen in walk(0, len(data_stream)):
        if rtype == 1006:  # Slide container
            current = []
            slides.append(current)
            continue
        if rtype in (4008, 4009):
            text = _doc_clean(_ppt_atom_text(data_stream[body_start:body_start + rlen])).strip()
            if len(text) < 2 or not any(ch.isalpha() for ch in text):
                continue
            printable = sum(1 for ch in text if ch in "\n\t" or ord(ch) >= 32) / len(text)
            if printable < 0.8:
                continue
            (current if current is not None else orphan).append(text)
    units = ["\n".join(s) for s in slides if s]
    if orphan and not units:
        units = ["\n".join(orphan)]
    if not units:
        raise DocumentError("corrupted_document", "No slides with text found in this PowerPoint file.")
    return _finish(_join_units(units), "ppt", "slide")


def _extract_xls(data):
    try:
        import xlrd
    except ImportError as exc:  # pragma: no cover - declared dependency
        raise DocumentError(
            "corrupted_document", "Legacy Excel support is unavailable on the server.") from exc

    def _check_encrypted(raw):
        if raw[:8] == b"\xd0\xcf\x11\xe0":
            _open_ole(raw)  # raises protected_document when encrypted

    _check_encrypted(data)
    try:
        book = xlrd.open_workbook(file_contents=data)
    except Exception as exc:
        raise DocumentError("corrupted_document", "This Excel file could not be read.") from exc
    units = []
    for sheet in book.sheets():
        lines = []
        for r in range(sheet.nrows):
            cells = []
            for c in range(sheet.ncols):
                cell = sheet.cell(r, c)
                if cell.ctype == xlrd.XL_CELL_EMPTY:
                    continue
                if cell.ctype == xlrd.XL_CELL_DATE:
                    try:
                        value = str(xlrd.xldate_as_datetime(cell.value, book.datemode).date())
                    except Exception:
                        value = str(cell.value)
                elif cell.ctype == xlrd.XL_CELL_NUMBER and float(cell.value).is_integer():
                    value = str(int(cell.value))
                elif cell.ctype == xlrd.XL_CELL_BOOLEAN:
                    value = "TRUE" if cell.value else "FALSE"
                else:
                    value = str(cell.value).strip()
                if value:
                    # Spreadsheet column letters (A..Z, AA..): xlrd 2.x has
                    # no public colname helper.
                    label, n = "", c + 1
                    while n:
                        n, rem = divmod(n - 1, 26)
                        label = chr(65 + rem) + label
                    cells.append(f"{label}{r + 1}: {value}")
            if cells:
                lines.append(" | ".join(cells))
        if lines:
            lines[0] = f"[{sheet.name}] " + lines[0]
        units.append("\n".join(lines))
    return _finish(_join_units(units), "xls", "sheet")


# --------------------------------------------------------------------------
# Images (OCR)
# --------------------------------------------------------------------------

def _extract_image(data, langs=None):
    try:
        from PIL import Image
        with Image.open(io.BytesIO(data)) as img:
            img.verify()
    except Exception as exc:
        raise DocumentError("corrupted_document", "This image file is damaged.") from exc
    text = ocr_image_bytes(data, langs)
    if len(text.strip()) < 10:
        raise DocumentError(
            "unreadable_document",
            "No readable text could be found in this image. Try a clearer photo or scan.")
    return {"text": text, "format": "image", "unit_kind": "page", "needs_ocr": False}


_EXTRACTORS = {
    "txt": _extract_txt,
    "markdown": _extract_markdown,
    "csv": _extract_csv,
    "docx": _extract_docx,
    "pptx": _extract_pptx,
    "xlsx": _extract_xlsx,
    "odt": _extract_odt,
    "ods": _extract_ods,
    "odp": _extract_odp,
    "tsv": _extract_tsv,
    "doc": _extract_doc,
    "ppt": _extract_ppt,
    "xls": _extract_xls,
}


def extract_document(data, filename="", langs=None):
    """Extract text from raw file bytes. Returns a dict with text/format/unit_kind.

    PDF is intentionally not handled here (views owns the column-aware PDF
    extractor); a ``pdf`` format raises DocumentError('use_pdf_pipeline').
    """
    if len(data) > MAX_FILE_BYTES:
        raise DocumentError(
            "file_too_large",
            f"This file exceeds the {MAX_FILE_BYTES // (1024 * 1024)} MB limit.",
            supported_details())
    fmt = detect_format(data, filename)
    if fmt == "pdf":
        raise DocumentError("use_pdf_pipeline", "PDF extraction is handled by the PDF pipeline.")
    if fmt == "image":
        return _extract_image(data, langs)
    return _EXTRACTORS[fmt](data)
