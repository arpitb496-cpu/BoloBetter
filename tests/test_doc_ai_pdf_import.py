"""Offline tests for Product #5: Sarvam Document AI Parse PDF script import."""

from __future__ import annotations

import zlib
from pathlib import Path
from types import SimpleNamespace

import pytest
from fastapi.testclient import TestClient
from sarvamai.core.api_error import ApiError

from bolobetter.app import create_app
from bolobetter.doc_ai import (
    DOC_AI_PARSE_MODEL,
    MAX_IMPORTED_SCRIPT_CHARS,
    MAX_LOCAL_PDF_PAGES,
    MAX_PDF_BYTES,
    parse_pdf_script,
    validate_pdf_bytes,
)

SENTINEL_KEY = "sk_sentinel_doc_ai_secret_12345"


def make_minimal_pdf_bytes(text: str = "BoloBetter Test Script", *, page_count: int = 1, encrypted: bool = False) -> bytes:
    """Build a syntactically valid 1-or-multi-page PDF byte payload offline."""
    escaped = text.replace("\\", "\\\\").replace("(", "\\(").replace(")", "\\)")
    stream = f"BT /F1 12 Tf 72 720 Td ({escaped}) Tj ET".encode("latin-1", errors="replace")
    content_obj_id = 3 + page_count
    kids_refs = " ".join(f"{3 + idx} 0 R" for idx in range(page_count))
    objects = [
        b"1 0 obj\n<< /Type /Catalog /Pages 2 0 R >>\nendobj\n",
        f"2 0 obj\n<< /Type /Pages /Kids [{kids_refs}] /Count {page_count} >>\nendobj\n".encode("ascii"),
    ]
    for idx in range(page_count):
        obj_id = 3 + idx
        objects.append(
            f"{obj_id} 0 obj\n<< /Type /Page /Parent 2 0 R /MediaBox [0 0 612 792] /Contents {content_obj_id} 0 R >>\nendobj\n".encode("ascii")
        )
    objects.append(
        f"{content_obj_id} 0 obj\n<< /Length {len(stream)} >>\nstream\n".encode("ascii")
        + stream
        + b"\nendstream\nendobj\n"
    )
    if encrypted:
        enc_obj_id = content_obj_id + 1
        objects.append(f"{enc_obj_id} 0 obj\n<< /Filter /Standard /V 2 /R 3 >>\nendobj\n".encode("ascii"))

    out = bytearray(b"%PDF-1.4\n")
    offsets = []
    for obj in objects:
        offsets.append(len(out))
        out.extend(obj)
    xref_pos = len(out)
    out.extend(f"xref\n0 {len(objects) + 1}\n0000000000 65535 f \n".encode("ascii"))
    for off in offsets:
        out.extend(f"{off:010d} 00000 n \n".encode("ascii"))
    encrypt_entry = f" /Encrypt {content_obj_id + 1} 0 R" if encrypted else ""
    out.extend(
        f"trailer\n<< /Size {len(objects) + 1} /Root 1 0 R{encrypt_entry} >>\nstartxref\n{xref_pos}\n%%EOF\n".encode("ascii")
    )
    return bytes(out)


def make_objstm_pdf_bytes(*, page_count: int = 1, encrypted_xref: bool = False) -> bytes:
    """Build a PDF 1.5+ file with `/ObjStm` compressed catalog/pages and `/Type /XRef`."""
    kids_refs = " ".join(f"{3 + idx} 0 R" for idx in range(page_count))
    inner_entries = [
        (1, b"<< /Type /Catalog /Pages 2 0 R >>"),
        (2, f"<< /Type /Pages /Kids [{kids_refs}] /Count {page_count} >>".encode("ascii")),
    ]
    for idx in range(page_count):
        inner_entries.append((3 + idx, b"<< /Type /Page /Parent 2 0 R /MediaBox [0 0 612 792] >>"))

    bodies = bytearray()
    header_parts = []
    for obj_id, body in inner_entries:
        header_parts.append(f"{obj_id} {len(bodies)}")
        bodies.extend(body + b"\n")
    header_bytes = (" ".join(header_parts) + "\n").encode("ascii")
    raw_objstm = header_bytes + bytes(bodies)
    compressed_objstm = zlib.compress(raw_objstm)

    objstm_id = 3 + page_count
    xref_id = objstm_id + 1
    objstm_obj = (
        f"{objstm_id} 0 obj\n<< /Type /ObjStm /N {len(inner_entries)} /First {len(header_bytes)} /Filter /FlateDecode /Length {len(compressed_objstm)} >>\nstream\n".encode("ascii")
        + compressed_objstm
        + b"\nendstream\nendobj\n"
    )
    encrypt_field = b" /Encrypt 99 0 R" if encrypted_xref else b""
    xref_stream_data = b"\x00\x00\x00"
    xref_obj_prefix = (
        f"{xref_id} 0 obj\n<< /Type /XRef /Size {xref_id + 1} /Root 1 0 R{encrypt_field.decode('ascii')} /W [1 2 1] /Length {len(xref_stream_data)} >>\nstream\n".encode("ascii")
        + xref_stream_data
        + b"\nendstream\nendobj\n"
    )

    out = bytearray(b"%PDF-1.5\n")
    out.extend(objstm_obj)
    xref_pos = len(out)
    out.extend(xref_obj_prefix)
    out.extend(f"startxref\n{xref_pos}\n%%EOF\n".encode("ascii"))
    return bytes(out)


class FakeDocAiNamespace:
    def __init__(
        self,
        *,
        statuses=("pending", "running", "completed"),
        documents=None,
        pages_total=1,
        pages_processed=1,
        status_error=None,
        api_error=None,
    ):
        self.statuses = list(statuses)
        self.documents = documents if documents is not None else []
        self.pages_total = pages_total
        self.pages_processed = pages_processed
        self.status_error = status_error
        self.api_error = api_error
        self.parse_calls = []
        self.status_calls = []
        self.results_calls = []

    def parse(self, **kwargs):
        self.parse_calls.append(kwargs)
        if self.api_error is not None:
            raise self.api_error
        initial_status = self.statuses.pop(0) if len(self.statuses) > 1 else "pending"
        return SimpleNamespace(job_id="docai-job-001", status=initial_status, run_id="run-1")

    def get_status(self, job_id: str, **kwargs):
        self.status_calls.append({"job_id": job_id, **kwargs})
        next_status = self.statuses.pop(0) if self.statuses else "completed"
        return SimpleNamespace(
            job_id=job_id,
            status=next_status,
            usage=SimpleNamespace(pages_total=self.pages_total, pages_processed=self.pages_processed),
            error=self.status_error,
        )

    def get_results(self, job_id: str, **kwargs):
        self.results_calls.append({"job_id": job_id, **kwargs})
        return SimpleNamespace(
            job_id=job_id,
            status="completed",
            usage=SimpleNamespace(pages_total=self.pages_total, pages_processed=self.pages_processed),
            documents=self.documents,
        )


class FakeDocAiClient:
    def __init__(self, doc_ai: FakeDocAiNamespace):
        self.doc_ai = doc_ai


def _block(text: str, *, reading_order: int, layout_tag: str = "paragraph", block_id: str = "b1"):
    return SimpleNamespace(block_id=block_id, text=text, layout_tag=layout_tag, reading_order=reading_order)


def test_pdf_validation_rejects_invalid_files_before_any_sdk_call():
    bad_client = FakeDocAiClient(FakeDocAiNamespace())
    client = TestClient(create_app(client_factory=lambda: bad_client))

    # Wrong extension
    res_txt = client.post(
        "/api/script/import-pdf",
        data={"language_code": "hi-IN"},
        files={"pdf_file": ("script.txt", b"hello", "text/plain")},
    )
    assert res_txt.status_code == 400
    assert ".pdf" in res_txt.json()["detail"]

    # Empty PDF
    res_empty = client.post(
        "/api/script/import-pdf",
        data={"language_code": "hi-IN"},
        files={"pdf_file": ("empty.pdf", b"", "application/pdf")},
    )
    assert res_empty.status_code == 400
    assert "empty" in res_empty.json()["detail"].lower()

    # Spoofed extension missing %PDF- header
    res_spoof = client.post(
        "/api/script/import-pdf",
        data={"language_code": "hi-IN"},
        files={"pdf_file": ("fake.pdf", b"not actually a pdf", "application/pdf")},
    )
    assert res_spoof.status_code == 400
    assert "%PDF-" in res_spoof.json()["detail"]

    # Exceeds 20 MiB
    oversized = b"%PDF-1.4\n" + (b"0" * MAX_PDF_BYTES)
    res_big = client.post(
        "/api/script/import-pdf",
        data={"language_code": "hi-IN"},
        files={"pdf_file": ("huge.pdf", oversized, "application/pdf")},
    )
    assert res_big.status_code == 400
    assert "20 MiB" in res_big.json()["detail"]

    # Rejects or-IN with od-IN guidance
    valid_pdf = make_minimal_pdf_bytes()
    res_odia = client.post(
        "/api/script/import-pdf",
        data={"language_code": "or-IN"},
        files={"pdf_file": ("script.pdf", valid_pdf, "application/pdf")},
    )
    assert res_odia.status_code == 400
    assert "od-IN" in res_odia.json()["detail"]

    # Rejects malformed PDF (missing startxref / %%EOF)
    res_trunc = client.post(
        "/api/script/import-pdf",
        data={"language_code": "hi-IN"},
        files={"pdf_file": ("broken.pdf", b"%PDF-1.4\n1 0 obj << /Type /Catalog >> endobj\n", "application/pdf")},
    )
    assert res_trunc.status_code == 400
    assert "malformed" in res_trunc.json()["detail"].lower()

    # Rejects encrypted PDF (classic trailer & XRef stream)
    for enc_pdf in (
        make_minimal_pdf_bytes(encrypted=True),
        make_objstm_pdf_bytes(page_count=1, encrypted_xref=True),
    ):
        res_enc = client.post(
            "/api/script/import-pdf",
            data={"language_code": "hi-IN"},
            files={"pdf_file": ("locked.pdf", enc_pdf, "application/pdf")},
        )
        assert res_enc.status_code == 400
        assert "encrypted" in res_enc.json()["detail"].lower()

    # Rejects multi-page PDFs (both classic xref and compressed /ObjStm) before any SDK call
    for multi_pdf in (
        make_minimal_pdf_bytes(page_count=2),
        make_objstm_pdf_bytes(page_count=3),
    ):
        res_multi = client.post(
            "/api/script/import-pdf",
            data={"language_code": "hi-IN"},
            files={"pdf_file": ("multi.pdf", multi_pdf, "application/pdf")},
        )
        assert res_multi.status_code == 400
        assert "1-page" in res_multi.json()["detail"]

    # Rejects spoofed /Count 1 when /Kids actually contains 2 pages
    spoofed = make_minimal_pdf_bytes(page_count=2).replace(b"/Count 2", b"/Count 1")
    res_spoof_count = client.post(
        "/api/script/import-pdf",
        data={"language_code": "hi-IN"},
        files={"pdf_file": ("spoofed.pdf", spoofed, "application/pdf")},
    )
    assert res_spoof_count.status_code == 400

    # Compressing single-page PDFs with /ObjStm + /XRef still passes pre-flight cleanly
    validated_objstm = validate_pdf_bytes(make_objstm_pdf_bytes(page_count=1), "compressed_1p.pdf")
    assert validated_objstm.page_count == 1

    assert bad_client.doc_ai.parse_calls == []


def test_import_pdf_endpoint_orders_blocks_excludes_headers_and_checks_sdk_contract():
    docs = [
        SimpleNamespace(
            filename="creator_script.pdf",
            warnings=[],
            pages=[
                SimpleNamespace(
                    page_num=1,
                    blocks=[
                        _block("Page 1", reading_order=99, layout_tag="footer", block_id="b_foot"),
                        _block(
                            "हमारी नई AI pipeline आपके Hindi script को check करती है।",
                            reading_order=2,
                            layout_tag="paragraph",
                            block_id="b2",
                        ),
                        _block("BoloBetter Header", reading_order=0, layout_tag="header", block_id="b_head"),
                        _block(
                            "दोस्तों, आज के creator workflow में आपका welcome है।",
                            reading_order=1,
                            layout_tag="section-title",
                            block_id="b1",
                        ),
                    ],
                )
            ],
        )
    ]
    fake_doc_ai = FakeDocAiNamespace(statuses=("pending", "running", "completed"), documents=docs)
    fake_client = FakeDocAiClient(fake_doc_ai)
    client = TestClient(create_app(client_factory=lambda: fake_client))

    health = client.get("/api/health").json()
    assert health["doc_ai_model"] == DOC_AI_PARSE_MODEL
    assert health["max_pdf_bytes"] == MAX_PDF_BYTES
    assert health["max_pdf_pages"] == MAX_LOCAL_PDF_PAGES

    pdf_bytes = make_minimal_pdf_bytes("Hindi Creator Script")
    res = client.post(
        "/api/script/import-pdf",
        data={"language_code": "unknown"},
        files={"pdf_file": ("creator_script.pdf", pdf_bytes, "application/pdf")},
    )
    assert res.status_code == 200
    assert res.headers.get("cache-control") == "no-store"
    body = res.json()

    assert body["job_id"] == "docai-job-001"
    assert body["status"] == "completed"
    assert body["language"] == "indic"
    assert body["pages_total"] == 1
    assert body["pages_processed"] == 1
    assert body["block_count"] == 2
    assert body["excluded_chrome_blocks"] == 2
    assert body["truncated"] is False
    assert body["imported_text"] == (
        "दोस्तों, आज के creator workflow में आपका welcome है।\n\n"
        "हमारी नई AI pipeline आपके Hindi script को check करती है।"
    )

    assert len(fake_doc_ai.parse_calls) == 1
    call = fake_doc_ai.parse_calls[0]
    assert call["language"] == "indic"
    assert call["output_format"] == "md"
    assert call["file"] == [("creator_script.pdf", pdf_bytes, "application/pdf")]
    assert call["request_options"] == {"timeout_in_seconds": 60, "max_retries": 0}
    assert len(fake_doc_ai.status_calls) == 2
    assert fake_doc_ai.results_calls[0]["format"] == "json"


def test_import_pdf_truncation_html_tables_and_partial_status():
    long_line = "यह हिंदी स्क्रिप्ट डॉक्यूमेंट एआई परीक्षण के लिए है। " * 80
    docs = [
        SimpleNamespace(
            filename="long.pdf",
            warnings=[],
            pages=[
                SimpleNamespace(
                    page_num=1,
                    blocks=[
                        _block("<table><tr><td>पंक्ति एक</td><td>भाग दो</td></tr></table>", reading_order=1, layout_tag="table"),
                        _block(long_line, reading_order=2, layout_tag="paragraph"),
                    ],
                )
            ],
        )
    ]
    fake_doc_ai = FakeDocAiNamespace(
        statuses=("pending", "partially_completed"),
        documents=docs,
        pages_total=2,
        pages_processed=1,
    )
    validated = validate_pdf_bytes(make_minimal_pdf_bytes(), "long.pdf")
    result = parse_pdf_script(
        pdf=validated,
        language_code="hi-IN",
        client=FakeDocAiClient(fake_doc_ai),
        poll_interval_seconds=0.0,
    )
    assert result.status == "partially_completed"
    assert result.truncated is True
    assert len(result.imported_text) <= MAX_IMPORTED_SCRIPT_CHARS
    assert "पंक्ति एक भाग दो" in result.imported_text
    assert len(result.warnings) == 2


def test_doc_ai_failures_and_api_errors_are_sanitized(monkeypatch):
    monkeypatch.setenv("SARVAM_API_KEY", SENTINEL_KEY)

    # Terminal failed job status -> 502 without leaking key
    fail_doc_ai = FakeDocAiNamespace(
        statuses=("pending", "failed"),
        status_error=SimpleNamespace(code="PDF_CORRUPT", message=f"Cannot parse PDF {SENTINEL_KEY}"),
    )
    client_fail = TestClient(create_app(client_factory=lambda: FakeDocAiClient(fail_doc_ai)))
    res_fail = client_fail.post(
        "/api/script/import-pdf",
        data={"language_code": "hi-IN"},
        files={"pdf_file": ("broken.pdf", make_minimal_pdf_bytes(), "application/pdf")},
    )
    assert res_fail.status_code == 502
    assert SENTINEL_KEY not in res_fail.json()["detail"]
    assert "docai-job-001" in res_fail.json()["detail"]

    # Documented HTTP ApiError (402 / 429) -> safe sanitized error
    api_err = ApiError(
        status_code=402,
        headers={"api-subscription-key": SENTINEL_KEY},
        body={"error": {"code": "insufficient_quota_error", "message": f"Denied {SENTINEL_KEY}", "request_id": "req-docai-402"}},
    )
    err_doc_ai = FakeDocAiNamespace(api_error=api_err)
    client_err = TestClient(create_app(client_factory=lambda: FakeDocAiClient(err_doc_ai)))
    res_402 = client_err.post(
        "/api/script/import-pdf",
        data={"language_code": "hi-IN"},
        files={"pdf_file": ("script.pdf", make_minimal_pdf_bytes(), "application/pdf")},
    )
    assert res_402.status_code == 402
    assert SENTINEL_KEY not in res_402.json()["detail"]
    assert "req-docai-402" in res_402.json()["detail"]

    # Cross-origin CSRF protection applies to /api/script/import-pdf
    res_csrf = client_err.post(
        "/api/script/import-pdf",
        headers={"Origin": "https://evil.example"},
        data={"language_code": "hi-IN"},
        files={"pdf_file": ("script.pdf", make_minimal_pdf_bytes(), "application/pdf")},
    )
    assert res_csrf.status_code == 403


def test_public_static_demo_keeps_pdf_import_isolated():
    import re

    repo = Path(__file__).resolve().parent.parent
    pub_html = (repo / "public" / "index.html").read_text(encoding="utf-8")
    pub_js = (repo / "public" / "app.js").read_text(encoding="utf-8")
    local_html = (repo / "bolobetter" / "static" / "index.html").read_text(encoding="utf-8")
    eval_doc = (repo / "docs" / "evaluation.md").read_text(encoding="utf-8")
    assert "import-pdf" not in pub_html
    assert "import-pdf" not in pub_js
    assert "doc_ai" not in pub_js
    assert "job_id" not in pub_html
    assert "job_id" not in pub_js
    # Ensure no UUID job IDs or rupee billing balances leaked into public assets or evaluation report
    uuid_re = re.compile(r"\b[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}\b", re.IGNORECASE)
    for asset_text in (pub_html, pub_js, eval_doc):
        assert not uuid_re.search(asset_text)

    # Public & local Evaluation Report include only public-safe single-PDF summary
    for html_doc in (pub_html, local_html):
        assert "72/72 spoken words" in html_doc
        assert "380/380 whitespace-normalized body chars" in html_doc
        assert "4/4 body paragraphs" in html_doc
        assert "8.42 s" in html_doc
        assert "not a general accuracy claim" in html_doc
        assert "local app only" in html_doc

    assert 'availability: "local_app_only"' in pub_js
