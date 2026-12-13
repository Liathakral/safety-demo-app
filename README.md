# Site safety demo

A Docker-first prototype of an image-based construction-site safety workflow. Upload a site
photo, run open-vocabulary computer vision, store candidate findings, and deliver alerts for
higher-severity findings through a background worker.

**Two-stage computer vision is enabled in Docker:** the API first uses
[OWLv2](https://huggingface.co/google/owlv2-base-patch16-ensemble) to propose candidate regions,
then uses [CLIP](https://huggingface.co/openai/clip-vit-base-patch32) to compare each candidate crop
against a hazard description and a safer alternative. It does not use the uploaded filename to decide
what hazards are present. The older
`KeywordStubDetector` remains available for deterministic tests and lightweight local runs.

> **Important limitation:** OWLv2 and CLIP are general-purpose vision models, not
> construction-safety-certified models. CLIP provides a second visual consistency check; its
> score is not a calibrated probability and it cannot reliably establish all site context.
> Findings remain review suggestions, not confirmed violations or a replacement for a competent
> safety inspection. If CLIP is inconclusive or unavailable, the candidate is retained and marked
> for human review rather than discarded.

## How it works

```mermaid
flowchart LR
    U[Browser dashboard] -->|upload photo| A[FastAPI API]
    A -->|validate image bytes| D[OWLv2 detector]
    D -->|candidate labels, scores, boxes| V[CLIP crop verifier]
    V -->|supported / uncertain / not supported| A
    A -->|inspections, findings, verification| P[(PostgreSQL)]
    A -->|alert id| R[(Redis queue)]
    R --> W[Worker]
    W -->|mark delivered| P
    W -->|notify| N[Log now; chat or email later]
    U -->|poll results| A
```

1. The API validates the uploaded image by decoding it, then passes the actual image bytes to
   OWLv2. The filename is retained only as metadata.
2. OWLv2 evaluates safety-related text prompts and returns candidate labels, scores, and boxes.
   The detector keeps the strongest candidate for each hazard category.
3. A second model, CLIP, examines each candidate crop and compares two descriptions: the
   hazard condition and a safer alternative. It records `supported`, `uncertain`, or
   `not_supported`, along with its comparison score and explanation. This is a consistency
   check, not a calibrated probability or a semantic guarantee.
4. Bounding boxes and both model outputs are stored with each finding. The dashboard displays
   OWLv2's candidate score, CLIP's verification status, and the approximate image region.
5. Findings at or above `ALERT_MIN_SEVERITY` create database alerts unless CLIP returns
   `not_supported`. Uncertain findings remain visible and can still be reviewed by a person.
   After commit, the API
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
named `model-cache` volume at `/model-cache`. Both models are downloaded lazily on the first image upload and cached for later requests.
Inference runs on CPU, so the first upload and per-candidate verification may take a while.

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

Each finding includes `code`, `severity`, `label_en`, `label_ja`, OWLv2 `confidence`, a nullable
normalized `box`, `verification_status`, nullable `verification_score`, and a human-readable
`verification_note`. Verification statuses are `supported`, `uncertain`, `not_supported`, or
`not_run` (for the deterministic stub detector).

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
- **Bounding boxes and verification evidence are persisted.** The dashboard shows the primary
  candidate, second-model status, score, and explanation. A negative second-stage check suppresses
  automatic alerting but does not delete the candidate finding.
- **Additive schema update.** On startup, the API adds the nullable `findings.box` JSON column
  to databases created by the earlier demo.
- **Uploads are validated by decoding them as images**, not by trusting the content type.
  Filenames are stripped of path components and dashboard text is rendered with `textContent`.

## Next steps before real-world use

1. Evaluate prompts and thresholds on a representative, labelled construction-site dataset.
2. Train or fine-tune a construction-specific PPE model and validate worker-to-equipment matching.
3. Add temporal/context reasoning for hazards such as working at height or standing under a load.
4. Evaluate both models on a representative, labelled dataset and calibrate decision thresholds;
   CLIP's comparison score must not be interpreted as a probability.
5. Add human review, audit trails, and measured false-positive / false-negative rates.
6. Replace log-only notification with an approved channel such as email or a site messaging system.
