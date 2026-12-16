import base64
import io
import shutil
import subprocess
import wave
from uuid import uuid4

from cryptography.exceptions import InvalidTag
import pytest

from app import media
from app.database import project_scope


def wav():
    output = io.BytesIO()
    with wave.open(output, "wb") as stream:
        stream.setparams((1,2,16000,0,"NONE",""))
        stream.writeframes(bytes(32000))
    return output.getvalue()


def test_recordings_require_matching_signature_and_project_key(monkeypatch):
    raw = wav()
    for filename, mime, data in [
        ("test.mp3","audio/mpeg",raw), ("test.wav","video/mp4",raw),
        ("test.webm","video/webm",b"other"), ("test.wav","audio/wav",b""),
        ("test.mp4","video/mp4",bytes(media.LIMIT+1))
    ]:
        with pytest.raises(ValueError):
            media.validate(filename,mime,data)
    monkeypatch.setattr(media.settings(), "media_encryption_key", base64.b64encode(bytes(range(32))).decode())
    encrypted = media.protect(raw, "doc")
    assert encrypted != raw and media.unlock(encrypted, "doc") == raw
    with pytest.raises(InvalidTag):
        media.unlock(encrypted, "different")
    with project_scope(str(uuid4())), pytest.raises(InvalidTag):
        media.unlock(encrypted, "doc")


@pytest.mark.parametrize("duration, width", [("nan", 320),("0",320),("601",320),("2",100000)])
def test_untrusted_media_limits(monkeypatch, duration, width):
    import json
    def probe(args, root, timeout):
        assert args[0] == "ffprobe"
        (root/"info.json").write_text(json.dumps({"format":{"duration":duration},
            "streams":[{"codec_type":"video","width":width,"height":1080}]}))
    monkeypatch.setattr(media,"_run",probe)
    with pytest.raises(ValueError):
        media.extract("x.mp4","video/mp4",b"0000ftyp")


@pytest.mark.skipif(not shutil.which("ffmpeg"), reason="requires media worker binaries")
def test_local_audio_and_frame_ocr(tmp_path, monkeypatch):
    cli = tmp_path / "speech-fixture"
    cli.write_text("#!/bin/sh\ntest -s voice.wav && printf 'Local speech' > speech.txt\n")
    cli.chmod(0o700)
    monkeypatch.setattr(media,"CLI",str(cli))
    monkeypatch.setattr(media,"MODEL",str(cli))
    assert "Local speech" in media.extract("note.wav","audio/wav",wav())
    video = tmp_path/"test.mp4"
    subprocess.run(["ffmpeg","-loglevel","error","-f","lavfi","-i","color=white:s=640x360:d=2",
                    "-threads","1",str(video)],check=True,timeout=15)
    from app import jobs
    def ocr(name, data):
        assert name == "frame01.png"
        jobs.validate_png(data)
        return "Local frame"
    monkeypatch.setattr(jobs,"extract_text",ocr)
    assert "Local frame" in media.extract("test.mp4","video/mp4",video.read_bytes())
