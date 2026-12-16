import io
import subprocess
from pathlib import Path
from tempfile import TemporaryDirectory

from docx import Document
from icalendar import Calendar
from pypdf import PdfReader

from app.config import settings
from app import media
from app.database import connect, project_job
from app.documents import minio_client
from app.embeddings import embed_literal


def validate_png(raw: bytes) -> None:
    if len(raw) < 33 or raw[:16] != b"\x89PNG\r\n\x1a\n\x00\x00\x00\rIHDR":
        raise ValueError("Expected a PNG image")
    width = int.from_bytes(raw[16:20], "big")
    height = int.from_bytes(raw[20:24], "big")
    if not width or not height or width * height > 25_000_000:
        raise ValueError("PNG must contain at most 25 million pixels")


def validate_jpeg(raw: bytes) -> None:
    """Check JPEG structure and limit decoded pixels before invoking Tesseract.

    This is a lightweight preflight, not a full JPEG decoder. Tesseract still
    validates the underlying image and is bounded by the worker timeout.
    """
    if len(raw) < 16 or raw[:2] != b"\xff\xd8" or raw[-2:] != b"\xff\xd9":
        raise ValueError("Expected a JPEG image")
    position = 2
    start_of_frame = {0xC0, 0xC1, 0xC2, 0xC3, 0xC5, 0xC6, 0xC7,
                      0xC9, 0xCA, 0xCB, 0xCD, 0xCE, 0xCF}
    saw_frame = False
    while position < len(raw) - 2:
        if raw[position] != 0xFF:
            raise ValueError("Invalid JPEG marker")
        while position < len(raw) and raw[position] == 0xFF:
            position += 1
        if position >= len(raw):
            break
        marker = raw[position]
        position += 1
        if marker == 0xDA:  # Entropy data follows the start of scan.
            break
        if marker in {0x01, *range(0xD0, 0xD9)}:
            continue
        if position + 2 > len(raw):
            break
        length = int.from_bytes(raw[position:position + 2], "big")
        if length < 2 or position + length > len(raw):
            raise ValueError("Invalid JPEG segment length")
        if marker in start_of_frame:
            if length < 7:
                raise ValueError("Invalid JPEG frame")
            height = int.from_bytes(raw[position + 3:position + 5], "big")
            width = int.from_bytes(raw[position + 5:position + 7], "big")
            if not width or not height or width * height > 25_000_000:
                raise ValueError("JPEG must contain at most 25 million pixels")
            saw_frame = True
        position += length
    if not saw_frame:
        raise ValueError("JPEG frame dimensions not found")



# Convert scanned PDFs using local Poppler and Tesseract only. The limits guard
# CPU, memory, image decompression and worker-duration abuse.
MAX_SCANNED_PDF_BYTES = 12 * 1024 * 1024
MAX_SCANNED_PDF_PAGES = 8
MAX_RENDERED_PNG_BYTES = 20 * 1024 * 1024


def extract_pdf_text(raw: bytes) -> str:
    reader = PdfReader(io.BytesIO(raw))
    if reader.is_encrypted:
        raise ValueError("Encrypted PDFs must be decrypted before upload")
    pages = len(reader.pages)
    if not pages:
        raise ValueError("PDF has no pages")

    # Preserve selectable text page-by-page. A mixed PDF can contain both
    # searchable pages and scanned pages; deciding at document level silently
    # dropped the scanned pages whenever any selectable text was present.
    texts = [page.extract_text() or "" for page in reader.pages]
    if all(value.strip() for value in texts):
        return "\n\n".join(texts)

    if len(raw) > MAX_SCANNED_PDF_BYTES:
        raise ValueError("Scanned PDF exceeds the 12 MiB local OCR limit")
    if pages > MAX_SCANNED_PDF_PAGES:
        raise ValueError("Scanned PDF exceeds the 8-page local OCR limit; split the file")
    if not raw.startswith(b"%PDF-"):
        raise ValueError("Invalid PDF header")

    recognised: list[str] = []
    with TemporaryDirectory(prefix="engram-pdf-ocr-") as workdir:
        document_path = Path(workdir) / "source.pdf"
        document_path.write_bytes(raw)
        for page_number, page_text in enumerate(texts, start=1):
            if page_text.strip():
                recognised.append(page_text.strip())
                continue
            target = Path(workdir) / f"page-{page_number}"
            render = subprocess.run(
                [
                    "pdftoppm", "-f", str(page_number), "-l", str(page_number),
                    "-singlefile", "-scale-to", "1800", "-png",
                    str(document_path), str(target),
                ],
                stdout=subprocess.DEVNULL, stderr=subprocess.PIPE,
                timeout=30, check=False,
            )
            if render.returncode != 0:
                raise ValueError(f"Local PDF rendering failed on page {page_number}")
            image_path = target.with_suffix(".png")
            if not image_path.exists() or image_path.stat().st_size > MAX_RENDERED_PNG_BYTES:
                raise ValueError(f"PDF page {page_number} could not be rendered safely")
            image = image_path.read_bytes()
            validate_png(image)
            result = subprocess.run(
                ["tesseract", "stdin", "stdout", "-l", "eng"],
                input=image, capture_output=True, timeout=30, check=False,
            )
            if result.returncode != 0:
                raise ValueError(f"Local PDF OCR failed on page {page_number}")
            page_text = result.stdout.decode("utf-8", errors="replace").strip()
            if page_text:
                recognised.append(page_text)
    if not recognised:
        raise ValueError("Scanned PDF contains no recognisable text")
    return "\n\n".join(recognised)[:settings().capture_max_chars]


def extract_calendar_text(raw: bytes) -> str:
    if len(raw) > 5 * 1024 * 1024:
        raise ValueError("Calendar exports must be at most 5 MiB")
    calendar = Calendar.from_ical(raw)
    events = calendar.walk("VEVENT")
    if len(events) > 1000:
        raise ValueError("Calendar exports must contain at most 1,000 events")
    sections = []
    for event in events:
        if str(event.get("STATUS", "")).upper() == "CANCELLED":
            continue
        lines = [f"## {event.get('SUMMARY') or 'Untitled event'}"]
        for name, label in (
            ("DTSTART", "Start"), ("DTEND", "End"), ("RECURRENCE-ID", "Occurrence"),
            ("DURATION", "Duration"), ("LOCATION", "Location"), ("ORGANIZER", "Organizer"),
        ):
            value = event.get(name)
            if value is not None:
                decoded = getattr(value, "dt", value)
                if hasattr(decoded, "isoformat"):
                    decoded = decoded.isoformat()
                lines.append(f"- {label}: {decoded}")
        rule = event.get("RRULE")
        if rule:
            lines.append(f"- Recurrence: {rule.to_ical().decode('ascii')}")
        for name, label in (("EXDATE", "Excluded dates"), ("RDATE", "Additional dates")):
            if event.get(name):
                dates = event[name]
                if not isinstance(dates, list):
                    dates = [dates]
                lines.append(f"- {label}: " + ", ".join(value.to_ical().decode('utf-8') for value in dates))
        attendees = event.get("ATTENDEE", [])
        if not isinstance(attendees, list):
            attendees = [attendees]
        if attendees:
            lines.append("- Attendees: " + ", ".join(str(attendee) for attendee in attendees))
        if event.get("DESCRIPTION"):
            lines.extend(("", str(event["DESCRIPTION"])))
        sections.append("\n".join(lines))
    return "\n\n".join(sections)


def extract_text(filename: str, raw: bytes) -> str:
    suffix = Path(filename).suffix.lower()

    if suffix == ".ics":
        return extract_calendar_text(raw)

    if suffix in {".png", ".jpg", ".jpeg"}:
        if suffix == ".png":
            validate_png(raw)
        else:
            validate_jpeg(raw)
        result = subprocess.run(
            ["tesseract", "stdin", "stdout", "-l", "eng"],
            input=raw, capture_output=True, timeout=30, check=False,
        )
        if result.returncode:
            raise ValueError("Image text recognition failed")
        return result.stdout.decode("utf-8", errors="replace")[:settings().capture_max_chars]

    if suffix in {
        ".txt", ".md", ".csv", ".json", ".log", ".yaml", ".yml",
        ".py", ".ps1", ".sh", ".bash", ".js", ".jsx", ".ts", ".tsx",
        ".go", ".rs", ".java", ".cs", ".c", ".cc", ".cpp", ".h", ".hpp",
        ".sql", ".toml", ".ini", ".cfg", ".conf", ".xml", ".html", ".css",
    }:
        return raw.decode("utf-8", errors="replace")

    if suffix == ".pdf":
        return extract_pdf_text(raw)

    if suffix == ".docx":
        doc = Document(io.BytesIO(raw))
        return "\n".join(paragraph.text for paragraph in doc.paragraphs)

    raise ValueError(f"Unsupported document type: {suffix or 'unknown'}")


def chunks(text: str, target=1400, overlap=220):
    clean = "\n".join(line.rstrip() for line in text.splitlines()).strip()
    if not clean:
        return []
    output = []
    start = 0
    while start < len(clean):
        end = min(len(clean), start + target)
        if end < len(clean):
            boundary = max(clean.rfind("\n", start, end), clean.rfind(". ", start, end))
            if boundary > start + target // 2:
                end = boundary + 1
        output.append(clean[start:end].strip())
        if end >= len(clean):
            break
        start = max(start + 1, end - overlap)
    return [value for value in output if value]


@project_job
def process_document(document_id: str):
    with connect() as conn:
        doc = conn.execute("SELECT * FROM documents WHERE id=%s AND deleted_at IS NULL", (document_id,)).fetchone()
        if not doc:
            return
        conn.execute("UPDATE documents SET status='processing', extraction_error=NULL WHERE id=%s", (document_id,))
        conn.commit()

    response = None
    try:
        response = minio_client().get_object(settings().minio_bucket, doc["object_key"])
        recording = doc.get("source_type") == "recording"
        raw = response.read(media.LIMIT+29) if recording else response.read()
        if recording:
            raw = media.unlock(raw, str(doc["id"]))
            text = media.extract(doc["filename"], doc["content_type"], raw)
        else:
            text = extract_text(doc["filename"], raw)
        parts = chunks(text, overlap=0 if recording else 220)
        if not parts and Path(doc["filename"]).suffix.lower() not in {".png", ".jpg", ".jpeg"}:
            raise ValueError("No extractable text found")

        with connect() as conn:
            conn.execute("DELETE FROM document_chunks WHERE document_id=%s", (document_id,))
            for index, part in enumerate(parts):
                conn.execute(
                    """
                    INSERT INTO document_chunks(document_id, chunk_index, content, embedding)
                    VALUES (%s,%s,%s,%s::vector)
                    """,
                    (document_id, index, part, None if recording else embed_literal(part)),
                )
            conn.execute(
                "UPDATE documents SET status='ready', processed_at=now() WHERE id=%s",
                (document_id,),
            )
            conn.commit()

        if parts and doc.get("source_type") in {"browser_capture", "photo", "github", "gmail", "google_calendar",
                "markdown", "notion", "onenote", "outlook", "m365_calendar", "onedrive", "sharepoint", "google_drive", "dropbox"}:
            try:
                from app.document_memory_import import create_job
                create_job(
                    document_id,
                    f"system:{doc['source_type']}",
                    str(doc["owner_id"]) if doc["owner_id"] else None,
                )
            except Exception:
                # The source document remains valid even if automatic memory analysis
                # is already queued or temporarily unavailable.
                pass
    except Exception as exc:
        with connect() as conn:
            conn.execute(
                "UPDATE documents SET status='failed', extraction_error=%s, processed_at=now() WHERE id=%s",
                (str(exc)[:4000], document_id),
            )
            conn.commit()
        raise
    finally:
        if response is not None:
            response.close()
            response.release_conn()
