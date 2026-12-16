"""Opt-in, bounded recording import. Never invoke an external transcription service."""
import base64
import json
import math
from pathlib import Path
import secrets
import subprocess
from tempfile import TemporaryDirectory

from cryptography.hazmat.primitives.ciphers.aead import AESGCM
from fastapi import HTTPException

from app.config import settings
from app.database import connect, current_project_id, project_scope

LIMIT = 24 * 1024 * 1024
FORMATS = {".wav": ("wav", "audio/wav"), ".mp3": ("mp3", "audio/mpeg"),
           ".m4a": ("mov", "audio/mp4"), ".mp4": ("mov", "video/mp4"),
           ".webm": ("matroska", "video/webm")}
CLI = "/run/engram-speech/whisper-cli"
MODEL = "/run/engram-speech/model.bin"


def cipher():
    try:
        key = base64.b64decode(settings().media_encryption_key or "", validate=True)
        if len(key) == 32:
            return AESGCM(key)
    except ValueError:
        pass
    raise HTTPException(503, "Recording import requires a configured media encryption key")


def protect(raw, document_id):
    nonce = secrets.token_bytes(12)
    return nonce + cipher().encrypt(nonce, raw, f"{current_project_id()}:{document_id}".encode())


def unlock(raw, document_id):
    return cipher().decrypt(raw[:12], raw[12:], f"{current_project_id()}:{document_id}".encode())


def validate(filename, mime, raw):
    suffix = Path(filename).suffix.lower()
    if not (1 <= len(raw) <= LIMIT) or suffix not in FORMATS:
        raise ValueError("Choose a recording of at most 24 MiB")
    expected = FORMATS[suffix][1]
    if mime not in {expected, "audio/x-wav" if suffix == ".wav" else expected,
                    "audio/x-m4a" if suffix == ".m4a" else expected}:
        raise ValueError("Recording type does not match its extension")
    if not {".wav": raw[:4] == b"RIFF" and raw[8:12] == b"WAVE",
            ".mp3": raw.startswith(b"ID3") or (len(raw)>1 and raw[0]==255 and raw[1]&224==224),
            ".mp4": raw[4:8] == b"ftyp", ".m4a": raw[4:8] == b"ftyp",
            ".webm": raw.startswith(b"\x1a\x45\xdf\xa3")}[suffix]:
        raise ValueError("Invalid recording signature")
    return suffix


def _run(args, cwd, timeout):
    try:
        subprocess.run(["prlimit", "--as=2147483648", "--fsize=20971520", "--cpu="+str(timeout), "--", *args],
                       stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
                       cwd=cwd, timeout=timeout, check=True,
                       env={"PATH":"/usr/bin:/bin", "HOME":str(cwd), "OMP_NUM_THREADS":"2"})
    except (subprocess.SubprocessError, OSError):
        raise ValueError("Local media processing failed or reached a resource limit") from None


def extract(filename, mime, raw):
    suffix = validate(filename, mime, raw)
    video = suffix in {".mp4", ".webm"}
    with TemporaryDirectory() as tmp:
        root = Path(tmp)
        (root/"input").write_bytes(raw)
        options = ["-v","error","-protocol_whitelist","file","-f",FORMATS[suffix][0]]
        _run(["ffprobe", *options, "-show_entries", "format=duration:stream=codec_type,width,height,codec_name",
              "-of","json","-o","info.json","input"], root, 15)
        info = json.loads((root/"info.json").read_bytes())
        duration = float(info.get("format", {}).get("duration", "0"))
        if not math.isfinite(duration) or not 0 < duration <= 600:
            raise ValueError("Recording must have a known duration of at most ten minutes")
        streams = info.get("streams", [])
        if not 1 <= len(streams) <= 2 or any(s.get("codec_type") not in {"video","audio"} for s in streams):
            raise ValueError("Unsupported media streams")
        frames = [s for s in streams if s["codec_type"] == "video"]
        audio = [s for s in streams if s["codec_type"] == "audio"]
        if len(frames) != int(video) or len(audio) > 1 or (not video and not audio):
            raise ValueError("Unsupported media layout")
        if video and not 0 < frames[0].get("width", 0)*frames[0].get("height", 0) <= 3840*2160:
            raise ValueError("Frame size exceeds 4K")
        cmd = ["ffmpeg","-nostdin","-threads","2",*options,"-i","input"]
        parts = []
        if audio:
            if not Path(CLI).is_file() or not Path(MODEL).is_file():
                raise ValueError("Local speech model unavailable. Install it on the worker and retry.")
            _run([*cmd,"-map","0:a:0","-vn","-t","600","-ac","1","-ar","16000","-c:a","pcm_s16le","voice.wav"],root,45)
            _run([CLI,"-m",MODEL,"-f","voice.wav","-t","2","-l","auto","-otxt","-of","speech"],root,300)
            speech = (root/"speech.txt").read_text(encoding="utf-8").strip()
            if speech:
                parts.append("Transcript\n" + speech)
        if video:
            _run([*cmd,"-map","0:v:0","-an","-t","600","-vf","fps=1/60:start_time=0:round=up,scale=960:-2",
                  "-frames:v","10","-threads","1","frame%02d.png"],root,60)
            from app.jobs import extract_text
            for i, frame in enumerate(sorted(root.glob("frame*.png"))[:10]):
                text = extract_text(frame.name, frame.read_bytes()).strip()
                if text:
                    parts.append(f"Frame near {i:02}:00\n{text}")
        if not parts:
            raise ValueError("No speech or readable text was detected")
        return "\n\n".join(parts)[:100000]


def expire_originals():
    from app.documents import minio_client
    with connect() as conn:
        projects = conn.execute("SELECT id FROM projects").fetchall()
    for project in projects:
        with project_scope(str(project["id"])), connect() as conn:
            rows = conn.execute("""
                SELECT id,object_key FROM documents WHERE source_type='recording'
                 AND NOT (source_metadata ? 'original_removed')
                 AND created_at < now() - interval '1 day' * %s LIMIT 25 FOR UPDATE SKIP LOCKED
            """, (max(1,min(365,settings().media_retention_days)),)).fetchall()
            for row in rows:
                minio_client().remove_object(settings().minio_bucket, row["object_key"])
                conn.execute("""UPDATE documents SET source_metadata=source_metadata ||
                             jsonb_build_object('original_removed',true) WHERE id=%s""", (row["id"],))
