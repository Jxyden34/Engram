"""v3.4 locally processed photo sources and bounded JPEG preflight."""
import asyncio
import io
from types import SimpleNamespace

import pytest
from fastapi import HTTPException, UploadFile

from app import documents, jobs


def jpeg(width=32, height=32):
    # Valid-sized SOF0 header with a scan marker. This exercises preflight,
    # not actual JPEG decode, which remains the responsibility of Tesseract.
    frame = b"\xff\xc0\x00\x11\x08" + height.to_bytes(2, "big") + width.to_bytes(2, "big")
    frame += b"\x03\x01\x11\x00\x02\x11\x00\x03\x11\x00"
    return b"\xff\xd8" + frame + b"\xff\xda" + b"\xff\xd9"


def test_jpeg_rejects_wrong_magic_missing_frame_and_pixel_bombs():
    jobs.validate_jpeg(jpeg())
    with pytest.raises(ValueError, match="Expected a JPEG"):
        jobs.validate_jpeg(b"this is not an image")
    with pytest.raises(ValueError, match="dimensions not found"):
        jobs.validate_jpeg(b"\xff\xd8\xff\xda\xff\xd9" + b" " * 20 + b"\xff\xd9")
    with pytest.raises(ValueError, match="25 million pixels"):
        jobs.validate_jpeg(jpeg(width=6000, height=6000))


def test_jpeg_ocr_runs_locally_and_caps_recognised_text(monkeypatch):
    call = []

    def fake_run(args, **kwargs):
        call.append((args, kwargs))
        return SimpleNamespace(returncode=0, stdout=b"Receipt total: GBP 4.99")

    monkeypatch.setattr(jobs.subprocess, "run", fake_run)
    monkeypatch.setattr(jobs, "settings", lambda: SimpleNamespace(capture_max_chars=12))
    assert jobs.extract_text("receipt.jpg", jpeg()) == "Receipt tota"
    assert call[0][0][:2] == ["tesseract", "stdin"]
    assert call[0][1]["timeout"] == 30


def test_photo_upload_records_provenance_without_creating_a_memory(monkeypatch):
    recorded = []

    def store_bytes(*args, **kwargs):
        recorded.append((args, kwargs))
        return {"id": "photo-id", "filename": args[1], "source_type": kwargs["source_type"]}

    monkeypatch.setattr(documents, "settings", lambda: SimpleNamespace(max_upload_mb=10))
    monkeypatch.setattr(documents, "store_bytes", store_bytes)
    file = UploadFile(file=io.BytesIO(jpeg()), filename="phone.jpg")
    result = asyncio.run(documents.upload_photo(file, "user:demo", "person-id"))
    assert result["source_type"] == "photo"
    assert recorded[0][0][2] == "image/jpeg"
    assert recorded[0][1]["source_metadata"]["review_required"] is True
    assert recorded[0][1]["source_metadata"]["original_filename"] == "phone.jpg"
    assert len(recorded) == 1


def test_photo_upload_rejects_nonimage_and_bad_image_before_storage(monkeypatch):
    monkeypatch.setattr(documents, "settings", lambda: SimpleNamespace(max_upload_mb=10))
    monkeypatch.setattr(documents, "store_bytes", lambda *_args, **_kw: pytest.fail("invalid image reached storage"))
    for name, raw in [("pretend.jpg", b"not actually a photo"), ("notes.txt", jpeg())]:
        with pytest.raises(HTTPException) as error:
            asyncio.run(documents.upload_photo(UploadFile(file=io.BytesIO(raw), filename=name), "test", None))
        assert error.value.status_code == 415


def test_photo_endpoints_require_authenticated_document_scopes():
    from fastapi.testclient import TestClient
    from app.main import app

    client = TestClient(app, base_url="http://localhost")
    assert client.get("/api/v1/documents/test-id/preview").status_code == 401
    result = client.post(
        "/api/v1/documents/photos",
        files={"file": ("receipt.jpg", jpeg(), "image/jpeg")},
    )
    # Browser POSTs can be stopped by CSRF before reaching the auth guard.
    assert result.status_code in {401, 403}


def test_preview_rejects_nonimage_metadata_and_disables_browser_caching(monkeypatch):
    from starlette.requests import Request
    from app import main

    checked = []
    monkeypatch.setattr(main, "require", lambda request, scope: checked.append(scope))
    document = {"id": "photo-id", "filename": "receipt.jpg", "content_type": "image/jpeg", "object_key": "object"}
    monkeypatch.setattr(main, "get_document", lambda _id: document)

    class Object:
        def stream(self, _chunk_size):
            yield jpeg()
        def close(self):
            pass
        def release_conn(self):
            pass

    monkeypatch.setattr(main, "minio_client", lambda: SimpleNamespace(get_object=lambda *_args: Object()))
    request = Request({"type": "http", "method": "GET", "path": "/preview", "headers": []})
    result = main.document_image_preview("photo-id", request)
    assert checked == ["document:read"]
    assert result.headers["content-type"] == "image/jpeg"
    assert result.headers["cache-control"] == "private, no-store"
    assert result.headers["x-content-type-options"] == "nosniff"

    document["filename"] = "danger.svg"
    document["content_type"] = "image/svg+xml"
    with pytest.raises(HTTPException) as error:
        main.document_image_preview("photo-id", request)
    assert error.value.status_code == 415
