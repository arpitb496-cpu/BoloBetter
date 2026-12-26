"""Sarvam Document AI Parse integration for importing creator PDF scripts into BoloBetter."""

from __future__ import annotations

import html
import re
import time
import zlib
from dataclasses import dataclass, field
from pathlib import Path
from typing import Dict, List, Optional, Sequence, Set, Tuple

from sarvamai import SarvamAI

from .sarvam_client import create_sarvam_client
from .stt import SUPPORTED_LANGUAGE_CODES

DOC_AI_PARSE_MODEL = "sarvam-vision-v1"
MAX_PDF_BYTES = 20 * 1024 * 1024  # 20 MiB local upload limit
MAX_DOC_AI_PAGES = 20  # Sarvam Document AI Parse API limit per request
MAX_LOCAL_PDF_PAGES = 1  # Strictly enforce single-page uploads before any SDK call
MAX_IMPORTED_SCRIPT_CHARS = 3000  # Matches BoloBetter script-input limit
_MAX_DECOMPRESSED_OBJSTM_BYTES = 20 * 1024 * 1024

DOC_AI_SUPPORTED_LANGUAGES: Tuple[str, ...] = tuple(
    ["hi-IN", "en-IN", "indic"]
    + [code for code in SUPPORTED_LANGUAGE_CODES if code not in ("hi-IN", "en-IN", "unknown")]
)
DOC_AI_TERMINAL_STATUSES = frozenset({"completed", "partially_completed", "failed", "rejected"})
_EXCLUDED_LAYOUT_TAGS = frozenset({"header", "footer", "page-number", "page_number"})
_HTML_TAG_RE = re.compile(r"<[^>]+>")


class PdfValidationError(ValueError):
    """Raised when an uploaded PDF fails format, size, or header validation."""


class DocAiImportError(RuntimeError):
    """Raised when Sarvam Document AI job submission, polling, or parsing fails."""


@dataclass(frozen=True)
class ValidatedPdf:
    """Validated single-page PDF payload ready for Sarvam Document AI Parse."""

    filename: str
    content_type: str
    data: bytes
    page_count: int = 1


@dataclass(frozen=True)
class ParsedPdfScriptResult:
    """Sanitized result returned after Document AI Parse finishes."""

    job_id: str
    status: str
    filename: str
    language: str
    input_page_count: int
    pages_total: int
    pages_processed: int
    poll_attempts: int
    block_count: int
    excluded_chrome_blocks: int
    imported_text: str
    full_char_count: int
    truncated: bool
    latency_ms: float
    warnings: List[str] = field(default_factory=list)

    def to_dict(self) -> Dict[str, object]:
        return {
            "job_id": self.job_id,
            "status": self.status,
            "filename": self.filename,
            "language": self.language,
            "input_page_count": self.input_page_count,
            "pages_total": self.pages_total,
            "pages_processed": self.pages_processed,
            "poll_attempts": self.poll_attempts,
            "block_count": self.block_count,
            "excluded_chrome_blocks": self.excluded_chrome_blocks,
            "imported_text": self.imported_text,
            "full_char_count": self.full_char_count,
            "truncated": self.truncated,
            "latency_ms": self.latency_ms,
            "warnings": list(self.warnings),
        }


_PDF_HEADER_RE = re.compile(rb"^%PDF-([12]\.\d)\b")
_PDF_STARTXREF_RE = re.compile(rb"startxref\s+(\d+)\s+%%EOF")
_PDF_OBJ_START_RE = re.compile(rb"(?:^|[\r\n\s])(\d+)\s+(\d+)\s+obj\b")
_PDF_INDIRECT_REF_RE = re.compile(rb"(\d+)\s+\d+\s+R\b")


def _strip_pdf_literal_strings(raw: bytes) -> bytes:
    """Remove `(...)` literal string contents so regexes only inspect PDF structural tokens."""
    out = bytearray()
    depth = 0
    escaped = False
    for byte in raw:
        if depth > 0:
            if escaped:
                escaped = False
            elif byte == 0x5C:  # backslash
                escaped = True
            elif byte == 0x28:  # '('
                depth += 1
            elif byte == 0x29:  # ')'
                depth -= 1
                if depth == 0:
                    out.extend(b" ")
            continue
        if byte == 0x28:  # '('
            depth = 1
        else:
            out.append(byte)
    return bytes(out)


def _extract_balanced_dict(data: bytes, start_pos: int) -> Tuple[bytes, int]:
    """Extract top-level `<< ... >>` dictionary starting at or after `start_pos`."""
    idx = data.find(b"<<", start_pos)
    if idx == -1:
        return b"", start_pos
    depth = 0
    lit_depth = 0
    escaped = False
    n = len(data)
    i = idx
    while i < n:
        ch = data[i]
        if lit_depth > 0:
            if escaped:
                escaped = False
            elif ch == 0x5C:
                escaped = True
            elif ch == 0x28:
                lit_depth += 1
            elif ch == 0x29:
                lit_depth -= 1
            i += 1
            continue
        if ch == 0x28:
            lit_depth = 1
            i += 1
            continue
        if data[i : i + 2] == b"<<":
            depth += 1
            i += 2
            continue
        if data[i : i + 2] == b">>":
            depth -= 1
            i += 2
            if depth == 0:
                return data[idx:i], i
            continue
        i += 1
    return b"", start_pos


def _parse_objstm_entries(header_bytes: bytes, stream_bytes: bytes) -> Dict[int, bytes]:
    """Decompress a PDF 1.5+ `/ObjStm` stream and return `{obj_id: body_bytes}`."""
    stripped_header = _strip_pdf_literal_strings(header_bytes)
    n_match = re.search(rb"/N\s+(\d+)\b", stripped_header)
    first_match = re.search(rb"/First\s+(\d+)\b", stripped_header)
    if not n_match or not first_match:
        return {}
    obj_count = int(n_match.group(1))
    first_offset = int(first_match.group(1))
    if obj_count <= 0 or first_offset <= 0:
        return {}

    has_flate = re.search(rb"/Filter\s*(?:\[\s*)?/FlateDecode\b", stripped_header) is not None
    if has_flate:
        try:
            decompressor = zlib.decompressobj()
            raw_objstm = decompressor.decompress(stream_bytes, _MAX_DECOMPRESSED_OBJSTM_BYTES + 1)
            if len(raw_objstm) > _MAX_DECOMPRESSED_OBJSTM_BYTES:
                raise PdfValidationError("PDF object stream exceeds safe size limits.")
        except PdfValidationError:
            raise
        except zlib.error as exc:
            raise PdfValidationError("Uploaded PDF contains a corrupted compressed object stream.") from exc
    elif re.search(rb"/Filter\b", stripped_header):
        return {}
    else:
        raw_objstm = stream_bytes

    if first_offset > len(raw_objstm):
        raise PdfValidationError("Uploaded PDF contains a malformed object stream header.")

    try:
        pairs = [int(tok) for tok in raw_objstm[:first_offset].split()]
    except ValueError as exc:
        raise PdfValidationError("Uploaded PDF contains invalid object stream offsets.") from exc
    if len(pairs) < obj_count * 2:
        raise PdfValidationError("Uploaded PDF object stream is truncated.")

    parsed: Dict[int, bytes] = {}
    entries = [(pairs[2 * idx], pairs[2 * idx + 1]) for idx in range(obj_count)]
    for idx, (obj_id, rel_offset) in enumerate(entries):
        start = first_offset + rel_offset
        end = (
            first_offset + entries[idx + 1][1]
            if idx + 1 < len(entries)
            else len(raw_objstm)
        )
        if start < first_offset or end < start or end > len(raw_objstm):
            continue
        parsed[obj_id] = raw_objstm[start:end].strip()
    return parsed


def _scan_pdf_objects_and_trailers(data: bytes) -> Tuple[Dict[int, bytes], List[bytes]]:
    """Collect indirect object headers/bodies and trailer dicts without scanning media streams."""
    objects: Dict[int, bytes] = {}
    trailers: List[bytes] = []
    n = len(data)
    pos = 0

    while pos < n:
        match = _PDF_OBJ_START_RE.search(data, pos)
        if not match:
            break
        obj_id = int(match.group(1))
        body_start = match.end()

        # Scan for the matching endobj or stream keyword outside literal strings.
        scan = body_start
        lit_depth = 0
        escaped = False
        stream_kw_pos = -1
        endobj_pos = -1

        while scan < n:
            ch = data[scan]
            if lit_depth > 0:
                if escaped:
                    escaped = False
                elif ch == 0x5C:
                    escaped = True
                elif ch == 0x28:
                    lit_depth += 1
                elif ch == 0x29:
                    lit_depth -= 1
                scan += 1
                continue
            if ch == 0x28:
                lit_depth = 1
                scan += 1
                continue
            if data[scan : scan + 6] == b"stream" and (scan == body_start or data[scan - 1] in b" \t\r\n>"):
                after = data[scan + 6 : scan + 8]
                if after.startswith((b"\r\n", b"\n", b"\r")):
                    stream_kw_pos = scan
                    break
            if data[scan : scan + 6] == b"endobj" and (scan == body_start or data[scan - 1] in b" \t\r\n>]/"):
                after_end = data[scan + 6 : scan + 7]
                if not after_end or after_end in b" \t\r\n%":
                    endobj_pos = scan
                    break
            scan += 1

        if stream_kw_pos != -1:
            header_bytes = data[body_start:stream_kw_pos].strip()
            objects[obj_id] = header_bytes
            stripped_header = _strip_pdf_literal_strings(header_bytes)
            if re.search(rb"/Type\s*/XRef\b", stripped_header):
                trailers.append(header_bytes)

            stream_data_start = stream_kw_pos + 6
            if data[stream_data_start : stream_data_start + 2] == b"\r\n":
                stream_data_start += 2
            elif stream_data_start < n and data[stream_data_start : stream_data_start + 1] in (b"\n", b"\r"):
                stream_data_start += 1

            # Use explicit integer /Length when available so binary payloads cannot confuse scanning.
            len_match = re.search(rb"/Length\s+(\d+)\b(?!\s+\d+\s+R)", stripped_header)
            endstream_pos = -1
            if len_match:
                candidate_pos = stream_data_start + int(len_match.group(1))
                tail_slice = data[candidate_pos : candidate_pos + 16]
                es_rel = tail_slice.find(b"endstream")
                if es_rel != -1:
                    endstream_pos = candidate_pos + es_rel
            if endstream_pos == -1:
                endstream_pos = data.find(b"endstream", stream_data_start)
            if endstream_pos == -1:
                raise PdfValidationError("Uploaded PDF contains an unterminated binary stream.")

            if re.search(rb"/Type\s*/ObjStm\b", stripped_header):
                stream_bytes = data[stream_data_start:endstream_pos]
                for sub_id, sub_body in _parse_objstm_entries(header_bytes, stream_bytes).items():
                    objects.setdefault(sub_id, sub_body)

            next_endobj = data.find(b"endobj", endstream_pos + 9)
            pos = (next_endobj + 6) if next_endobj != -1 else (endstream_pos + 9)
        elif endobj_pos != -1:
            objects[obj_id] = data[body_start:endobj_pos].strip()
            pos = endobj_pos + 6
        else:
            raise PdfValidationError("Uploaded PDF contains an unterminated indirect object.")

    trailer_pos = 0
    while True:
        found = data.find(b"trailer", trailer_pos)
        if found == -1:
            break
        dict_bytes, end_pos = _extract_balanced_dict(data, found + 7)
        if dict_bytes:
            trailers.append(dict_bytes)
            trailer_pos = end_pos
        else:
            trailer_pos = found + 7

    return objects, trailers


def _count_pdf_pages_from_tree(
    node_id: int,
    objects: Dict[int, bytes],
    visited: Set[int],
) -> int:
    if node_id in visited:
        raise PdfValidationError("Uploaded PDF has a corrupted circular page tree.")
    if node_id not in objects:
        raise PdfValidationError("Uploaded PDF is missing a referenced page tree object.")

    visited.add(node_id)
    node_bytes = _strip_pdf_literal_strings(objects[node_id])
    type_match = re.search(rb"/Type\s*/([A-Za-z]+)\b", node_bytes)
    node_type = type_match.group(1) if type_match else b""

    kids_match = re.search(rb"/Kids\s*\[(.*?)\]", node_bytes, flags=re.DOTALL)
    indirect_kids_match = None if kids_match else re.search(rb"/Kids\s+(\d+)\s+\d+\s+R\b", node_bytes)

    if node_type == b"Pages" or kids_match or indirect_kids_match:
        if kids_match:
            kid_bytes = kids_match.group(1)
        elif indirect_kids_match:
            kid_arr_id = int(indirect_kids_match.group(1))
            if kid_arr_id not in objects:
                raise PdfValidationError("Uploaded PDF has a missing /Kids array object.")
            kid_bytes = _strip_pdf_literal_strings(objects[kid_arr_id])
        else:
            kid_bytes = b""

        kid_ids = [int(m.group(1)) for m in _PDF_INDIRECT_REF_RE.finditer(kid_bytes)]
        count_match = re.search(rb"/Count\s+(\d+)\b", node_bytes)
        declared_count = int(count_match.group(1)) if count_match else None
        if not kid_ids or declared_count is None:
            raise PdfValidationError("Uploaded PDF has an incomplete /Pages directory.")

        tree_total = sum(_count_pdf_pages_from_tree(kid_id, objects, visited) for kid_id in kid_ids)
        if tree_total != declared_count:
            raise PdfValidationError("Uploaded PDF page count metadata is inconsistent or malformed.")
        return tree_total

    if node_type == b"Page":
        return 1

    raise PdfValidationError("Uploaded PDF page tree contains an unrecognized page object.")


def inspect_pdf_structure(data: bytes) -> int:
    """Validate structural integrity, encryption absence, and exact page count from PDF bytes."""
    tail = data[max(0, len(data) - 4096) :]
    startxref_matches = list(_PDF_STARTXREF_RE.finditer(tail))
    if not startxref_matches:
        raise PdfValidationError(
            "Uploaded PDF is malformed or truncated (missing startxref / %%EOF marker)."
        )

    last_xref = startxref_matches[-1]
    startxref_offset = int(last_xref.group(1))
    after_eof = tail[last_xref.end() :].strip(b" \t\r\n\x00")
    if after_eof:
        raise PdfValidationError("Uploaded PDF contains trailing corrupted bytes after %%EOF.")
    if startxref_offset <= 0 or startxref_offset >= len(data):
        raise PdfValidationError("Uploaded PDF has an invalid cross-reference offset.")

    at_offset = data[startxref_offset : startxref_offset + 64].lstrip(b" \t\r\n")
    if not (at_offset.startswith(b"xref") or re.match(rb"\d+\s+\d+\s+obj\b", at_offset)):
        raise PdfValidationError("Uploaded PDF cross-reference pointer is corrupted.")

    objects, trailers = _scan_pdf_objects_and_trailers(data)
    if not trailers:
        raise PdfValidationError("Uploaded PDF is malformed (missing trailer or XRef dictionary).")

    root_id: Optional[int] = None
    for tr in trailers:
        cleaned_tr = _strip_pdf_literal_strings(tr)
        if re.search(rb"/Encrypt\b", cleaned_tr):
            raise PdfValidationError(
                "Encrypted or password-protected PDFs are not supported. Export an unlocked 1-page PDF first."
            )
        root_match = re.search(rb"/Root\s+(\d+)\s+\d+\s+R\b", cleaned_tr)
        if root_match:
            root_id = int(root_match.group(1))

    if root_id is None or root_id not in objects:
        raise PdfValidationError("Uploaded PDF is malformed (missing /Root catalog object).")

    catalog_bytes = _strip_pdf_literal_strings(objects[root_id])
    if re.search(rb"/Encrypt\b", catalog_bytes):
        raise PdfValidationError(
            "Encrypted or password-protected PDFs are not supported. Export an unlocked 1-page PDF first."
        )
    pages_match = re.search(rb"/Pages\s+(\d+)\s+\d+\s+R\b", catalog_bytes)
    if not pages_match:
        raise PdfValidationError("Uploaded PDF catalog is missing its /Pages root.")

    pages_root_id = int(pages_match.group(1))
    page_count = _count_pdf_pages_from_tree(pages_root_id, objects, set())
    if page_count < 1:
        raise PdfValidationError("Uploaded PDF has zero pages.")
    return page_count


def validate_pdf_bytes(
    data: bytes,
    filename: str,
    content_type: Optional[str] = None,
    *,
    max_pages: int = MAX_LOCAL_PDF_PAGES,
) -> ValidatedPdf:
    """Validate uploaded PDF extension, size, signature, encryption, integrity, and page limit."""
    safe_name = Path(filename or "script.pdf").name
    ext = Path(safe_name).suffix.lower()
    if ext != ".pdf":
        raise PdfValidationError(
            f"Unsupported document format '{ext or 'unknown'}'. Upload a .pdf script file."
        )
    if not data:
        raise PdfValidationError("Uploaded PDF file is empty.")
    if len(data) > MAX_PDF_BYTES:
        raise PdfValidationError("PDF file exceeds the 20 MiB upload limit.")

    head = data[:1024].lstrip(b"\xef\xbb\xbf \t\r\n")
    if not _PDF_HEADER_RE.match(head):
        raise PdfValidationError(
            "Uploaded file does not have a valid PDF header (%PDF-1.x / %PDF-2.x). Export as a valid PDF first."
        )

    page_count = inspect_pdf_structure(data)
    if page_count > max_pages:
        raise PdfValidationError(
            f"Only {max_pages}-page script PDFs are allowed right now (detected {page_count} pages). "
            "Export a single-page PDF to stay within the ₹0.50/page budget."
        )

    return ValidatedPdf(
        filename=safe_name,
        content_type=content_type or "application/pdf",
        data=data,
        page_count=page_count,
    )


def validate_doc_ai_language(language_code: str) -> str:
    """Validate BCP-47 language hint for Document AI Parse, guiding `or-IN` -> `od-IN`."""
    cleaned = (language_code or "").strip() or "hi-IN"
    if cleaned == "unknown":
        return "indic"
    if cleaned == "or-IN":
        raise PdfValidationError(
            "Unsupported language_code 'or-IN' for Document AI Parse. Use 'od-IN' for Odia."
        )
    if cleaned not in DOC_AI_SUPPORTED_LANGUAGES:
        raise PdfValidationError(
            f"Unsupported language_code '{cleaned}' for Document AI Parse. "
            "Use hi-IN, en-IN, indic, or a supported Indian BCP-47 code."
        )
    return cleaned


def _clean_block_text(raw_text: str) -> str:
    text = raw_text.strip()
    if not text:
        return ""
    if "<" in text and ">" in text:
        text = _HTML_TAG_RE.sub(" ", text)
        text = html.unescape(text)
    lines = [" ".join(line.split()) for line in text.splitlines()]
    return "\n".join(line for line in lines if line).strip()


def _truncate_cleanly(text: str, max_chars: int = MAX_IMPORTED_SCRIPT_CHARS) -> Tuple[str, bool]:
    if len(text) <= max_chars:
        return text, False
    candidate = text[:max_chars].rstrip()
    last_space = candidate.rfind(" ")
    if last_space > int(max_chars * 0.75):
        candidate = candidate[:last_space].rstrip()
    return candidate, True


def extract_script_from_parse_results(
    results: object,
    *,
    filename: str,
    language: str,
    job_id: str,
    status: str,
    latency_ms: float,
    input_page_count: int = 1,
    poll_attempts: int = 0,
    max_chars: int = MAX_IMPORTED_SCRIPT_CHARS,
) -> ParsedPdfScriptResult:
    """Assemble reading-order spoken script text from `DocAiParseResults` blocks."""
    documents: Sequence[object] = getattr(results, "documents", None) or []
    usage = getattr(results, "usage", None)
    pages_total = int(getattr(usage, "pages_total", 0) or 0)
    pages_processed = int(getattr(usage, "pages_processed", 0) or 0)

    kept_paragraphs: List[str] = []
    warnings: List[str] = []
    excluded_chrome = 0
    page_counter = 0

    for doc in documents:
        doc_warnings = getattr(doc, "warnings", None) or []
        for w in doc_warnings:
            cleaned_w = str(w).strip()
            if cleaned_w:
                warnings.append(cleaned_w)

        pages = sorted(
            getattr(doc, "pages", None) or [],
            key=lambda p: int(getattr(p, "page_num", 0) or 0),
        )
        page_counter += len(pages)
        for page in pages:
            blocks = sorted(
                getattr(page, "blocks", None) or [],
                key=lambda b: (
                    int(getattr(b, "reading_order", 0) or 0),
                    str(getattr(b, "block_id", "") or ""),
                ),
            )
            for block in blocks:
                layout_tag = str(getattr(block, "layout_tag", "") or "").strip().lower()
                raw_text = str(getattr(block, "text", "") or "")
                cleaned = _clean_block_text(raw_text)
                if not cleaned:
                    continue
                if layout_tag in _EXCLUDED_LAYOUT_TAGS:
                    excluded_chrome += 1
                    continue
                kept_paragraphs.append(cleaned)

    full_text = "\n\n".join(kept_paragraphs).strip()
    if not full_text:
        raise DocAiImportError(
            "Sarvam Document AI Parse completed without extracting readable script text from this PDF."
        )

    imported_text, truncated = _truncate_cleanly(full_text, max_chars=max_chars)
    resolved_pages_total = pages_total or page_counter
    resolved_pages_processed = pages_processed or page_counter
    if status == "partially_completed":
        warnings.append("Document AI reported partially_completed; verify extracted script before running STT.")
    if truncated:
        warnings.append(
            f"Extracted text ({len(full_text)} chars) was trimmed to BoloBetter's {max_chars}-character script limit."
        )

    return ParsedPdfScriptResult(
        job_id=job_id,
        status=status,
        filename=filename,
        language=language,
        input_page_count=input_page_count,
        pages_total=resolved_pages_total,
        pages_processed=resolved_pages_processed,
        poll_attempts=poll_attempts,
        block_count=len(kept_paragraphs),
        excluded_chrome_blocks=excluded_chrome,
        imported_text=imported_text,
        full_char_count=len(full_text),
        truncated=truncated,
        latency_ms=latency_ms,
        warnings=warnings,
    )


def parse_pdf_script(
    *,
    pdf: ValidatedPdf,
    language_code: str = "hi-IN",
    client: Optional[SarvamAI] = None,
    poll_interval_seconds: float = 1.5,
    max_poll_attempts: int = 30,
    max_total_wait_seconds: float = 60.0,
) -> ParsedPdfScriptResult:
    """Run Sarvam Document AI Parse on a validated single-page PDF and extract script text."""
    if pdf.page_count != MAX_LOCAL_PDF_PAGES:
        raise PdfValidationError(
            f"Only {MAX_LOCAL_PDF_PAGES}-page PDFs are supported right now (got {pdf.page_count} pages)."
        )
    resolved_lang = validate_doc_ai_language(language_code)
    sarvam_client = client if client is not None else create_sarvam_client(timeout=60.0)

    t0 = time.perf_counter()
    start_resp = sarvam_client.doc_ai.parse(
        file=[(pdf.filename, pdf.data, pdf.content_type)],
        language=resolved_lang,
        output_format="md",
        request_options={"timeout_in_seconds": 60, "max_retries": 0},
    )
    job_id = str(getattr(start_resp, "job_id", "") or "").strip()
    if not job_id:
        raise DocAiImportError("Sarvam Document AI Parse did not return a job_id.")

    terminal_status = str(getattr(start_resp, "status", "") or "").strip().lower()
    last_status_resp = None
    attempts = 0
    while terminal_status not in DOC_AI_TERMINAL_STATUSES:
        if attempts >= max_poll_attempts or (time.perf_counter() - t0) >= max_total_wait_seconds:
            raise DocAiImportError(
                f"Sarvam Document AI job timed out while waiting for completion [job_id={job_id}]."
            )
        if attempts > 0 and poll_interval_seconds > 0:
            time.sleep(poll_interval_seconds)
        attempts += 1
        last_status_resp = sarvam_client.doc_ai.get_status(
            job_id=job_id,
            request_options={"timeout_in_seconds": 30, "max_retries": 0},
        )
        terminal_status = str(getattr(last_status_resp, "status", "") or "").strip().lower()

    if terminal_status in ("failed", "rejected"):
        err_obj = getattr(last_status_resp, "error", None)
        err_code = getattr(err_obj, "code", None)
        err_msg = getattr(err_obj, "message", None)
        detail = f"Sarvam Document AI job {terminal_status} [job_id={job_id}]"
        if err_code or err_msg:
            detail += f": {' - '.join(str(x) for x in (err_code, err_msg) if x)}"
        raise DocAiImportError(detail)

    results = sarvam_client.doc_ai.get_results(
        job_id=job_id,
        format="json",
        request_options={"timeout_in_seconds": 30, "max_retries": 0},
    )
    latency_ms = round((time.perf_counter() - t0) * 1000.0, 2)
    return extract_script_from_parse_results(
        results,
        filename=pdf.filename,
        language=resolved_lang,
        job_id=job_id,
        status=terminal_status,
        latency_ms=latency_ms,
        input_page_count=pdf.page_count,
        poll_attempts=attempts,
    )
