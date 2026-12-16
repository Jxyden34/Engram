# Local recordings

Recording imports are opt-in. Give the API and worker a dedicated random
32-byte base64 MEDIA_ENCRYPTION_KEY. Back it up separately and retain it for
as long as originals must be readable. A missing key disables uploads.
Set MEDIA_RETENTION_DAYS between 1 and 365. The default is 7 days.

For CPU speech recognition, build the optional local runtime on the worker host.

```sh
docker build -f backend/Dockerfile.speech --output type=local,dest=speech-runtime backend
docker compose -f docker-compose.yml -f docker-compose.speech.yml up -d --build worker
```

The build downloads pinned whisper.cpp source and multilingual tiny weights
and checks their SHA-256 digests. Review the [engine](https://github.com/ggml-org/whisper.cpp)
and [model](https://huggingface.co/ggerganov/whisper.cpp) licenses before distribution.
Only the worker needs this read-only mount. Keep using the override when
recreating the worker. To disable recording imports, unset the API upload key
after expiring or exporting protected originals. Preserve backup keys.

Upload a WAV, MP3, M4A, MP4 or WebM from Documents. The maximum recording is
ten minutes and 24 MiB. The worker probes the container, limits decoded frames
to 4K, extracts mono audio locally and reads up to ten sampled video frames.
Transcripts are limited to 100,000 characters. Check recognition errors and
timestamps before acting on a transcript. Failed documents can be retried.

Originals use authenticated encryption with project and document identifiers.
The scheduler expires original objects independently of transcript retention.
Object storage versioning, backups and replicas require their own expiry rules.
Transcripts remain readable to project document readers in PostgreSQL. Enable
storage and backup encryption there. No automatic embedding or AI analysis
runs for recordings. Manually requesting analysis will send text to the
configured model. Review candidates in Memory Inbox before saving facts.

The isolated integration check on 16 December 2026 used the engine's bundled
sample WAV. Running as UID 10001 with networking disabled, the decoder and
pinned model returned a 119-character transcript containing the reference word.
The automated media tests cover signatures, encryption boundaries, duration,
pixel bounds, WAV conversion and MP4 sampling.
