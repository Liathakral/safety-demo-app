# Site safety demo

A Docker-first prototype of an image-based construction-site safety workflow. Upload a site
photo, run open-vocabulary computer vision, store candidate findings, and deliver alerts for
higher-severity findings through a background worker.

**Computer vision is enabled in Docker:** the API uses
[OWLv2](https://huggingface.co/google/owlv2-base-patch16-ensemble) to inspect image pixels.
It does not use the uploaded filename to decide what hazards are present. The older
`KeywordStubDetector` remains available for deterministic tests and lightweight local runs.

> **Important limitation:** OWLv2 is a general open-vocabulary object detector, not a
> construction-safety-certified model. Text prompts such as "a construction worker without a
> hard hat" can produce useful candidate regions, but a single image cannot reliably prove
> that PPE is absent or establish all site context. Treat findings as review suggestions, not
> confirmed violations or a replacement for a competent safety inspection.

## How it works

```mermaid
flowchart LR
    U[Browser dashboard] -->|upload photo| A[FastAPI API]
    A -->|validate image bytes| D[OWLv2 detector]
    D -->|labels, confidence, boxes| A
    A -->|inspections, findings, alerts| P[(PostgreSQL)]
    A -->|alert id| R[(Redis queue)]
    R --> W[Worker]
    W -->|mark delivered| P
    W -->|notify| N[Log now; chat or email later]
    U -->|poll results| A
```

1. The API validates the uploaded image by decoding it, then passes the actual image bytes to
   OWLv2. The filename is retained only as metadata.
2. OWLv2 evaluates safety-related text prompts and returns candidate labels, confidence scores,
   and bounding boxes. The detector keeps the strongest candidate for each hazard category.
3. Bounding boxes are normalized to the range 0–1 and stored with each finding. The dashboard
   displays the candidate label, model score, and approximate image region.
4. Findings at or above `ALERT_MIN_SEVERITY` create database alerts. After commit, the API
   queues alert IDs in Redis and the worker processes them asynchronously.

## Run with Docker (recommended)

Requires Docker Desktop and enough memory for CPU inference. Allow extra time and network access
on the first build/model download.

```bash
docker compose up --build
# Dashboard: http://localhost:8000
# API docs: http://localhost:8000/docs
```

The Compose configuration selects `DETECTOR=owlv2`, installs CPU-only PyTorch, and mounts a
named `model-cache` volume at `/model-cache`. The model is downloaded lazily on the first image
upload and cached for later requests. Inference runs on CPU, so it may take a while per image.

Useful environment settings:

| Variable | Default in Docker | Purpose |
|---|---:|---|
| `DETECTOR` | `owlv2` | `owlv2` for real image inference; `stub` for filename-based test detector |
| `DETECTOR_THRESHOLD` | `0.15` | Minimum model score accepted as a candidate (0–1) |
| `ALERT_MIN_SEVERITY` | `high` | Findings at or above this severity create alerts |
| `HF_HOME` | `/model-cache` | Hugging Face model cache |

To use the deterministic stub in Docker instead, set `DETECTOR=stub` in `docker-compose.yml`.
The stub is useful for testing the alert pipeline but is not computer vision.

## Detection categories

OWLv2 is prompted to look for candidate regions matching these descriptions:

| Code | Candidate description | Severity |
|---|---|---|
| `NO_HELMET` | Possible worker without a hard hat | high |
| `NO_VEST` | Possible worker without a high-visibility vest | high |
| `NO_HARNESS` | Possible missing fall-protection harness | critical |
| `UNDER_LOAD` | Worker potentially under a suspended load | critical |
| `OPEN_EDGE` | Potential unprotected edge or opening | critical |
| `CLUTTERED_PATH` | Potentially obstructed walkway | medium |

These are prompt-based hypotheses, not deterministic rules. In particular, detecting a worker
and not detecting a helmet is not sufficient evidence that the worker is bare-headed. Results
should be reviewed by a human. The score is the model's detection score, not a calibrated
probability that a safety violation occurred.

## API

| Method and path | Purpose |
|---|---|
| `POST /api/inspections` | Upload an image (multipart field `file`). Returns findings and alerts; 413 if too large; 415 if not an image |
| `GET /api/inspections?limit=20` | Newest inspections first |
| `GET /api/inspections/{id}` | One inspection, or 404 |
| `GET /api/alerts?status=queued\|delivered` | Alerts, newest first |
| `GET /health` | Checks the database and queue and reports the selected detector |

Each finding includes `code`, `severity`, `label_en`, `label_ja`, `confidence`, and a nullable
`box` object with normalized `x_min`, `y_min`, `x_max`, and `y_max` coordinates.

## Tests

```bash
make install
make test
```

Tests use the deterministic stub and fake model outputs; they do not download model weights.
The same API tests can run against PostgreSQL and Redis when `DATABASE_URL` and `REDIS_URL`
are set.

## Design decisions

- **Detector is injectable.** The API accepts a `Detector` implementation; tests use a
  deterministic stub while Docker selects OWLv2.
- **Lazy model loading.** The model is loaded on the first inference, not during API startup.
  This keeps health checks and Docker startup quick.
- **CPU-only Docker image.** It runs without CUDA or NVIDIA host drivers, trading inference
  speed for portability.
- **The database is the source of truth; the queue only carries an ID.** A failed delivery
  leaves the alert queued for inspection rather than pretending it was sent.
- **Enqueue after commit.** The worker can always find the alert row it is told about.
- **Bounding boxes are persisted.** The dashboard can show where the model found each candidate.
- **Additive schema update.** On startup, the API adds the nullable `findings.box` JSON column
  to databases created by the earlier demo.
- **Uploads are validated by decoding them as images**, not by trusting the content type.
  Filenames are stripped of path components and dashboard text is rendered with `textContent`.

## Next steps before real-world use

1. Evaluate prompts and thresholds on a representative, labelled construction-site dataset.
2. Train or fine-tune a construction-specific PPE model and validate worker-to-equipment matching.
3. Add temporal/context reasoning for hazards such as working at height or standing under a load.
4. Add human review, audit trails, and measured false-positive / false-negative rates.
5. Replace log-only notification with an approved channel such as email or a site messaging system.
