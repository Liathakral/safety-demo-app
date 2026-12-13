# Site safety demo

[![CI](https://github.com/YOUR-USERNAME/site-safety-demo/actions/workflows/ci.yml/badge.svg)](https://github.com/YOUR-USERNAME/site-safety-demo/actions/workflows/ci.yml)

A small backend and dashboard that shows the shape of a construction-site safety pipeline:
upload a site photo, detect hazards, store the results, and deliver alerts for serious
hazards through a background worker. It was built as a hands-on companion to a conversation
about AI-assisted site safety. It is a demo of the **plumbing**, not of computer vision.

> **The detector is a stub.** It reads hazards from the *file name* (for example
> `no-helmet-gate2.jpg`) and never looks at pixels. It sits behind a `Detector` interface, so a
> real model (ONNX, YOLO, a hosted vision API) can replace it without touching the API, the
> database or the worker.

## How it works

```mermaid
flowchart LR
    U[Browser dashboard] -->|upload photo| A[FastAPI API]
    A -->|validate image| D{Detector}
    D -->|findings| A
    A -->|inspections, findings, alerts| P[(PostgreSQL)]
    A -->|alert id| R[(Redis queue)]
    R --> W[Worker]
    W -->|mark delivered| P
    W -->|notify| N[Log now; chat or email later]
    U -->|poll alerts| A
```

1. `POST /api/inspections` checks that the upload is a real image, runs the detector, and saves
   the inspection, its findings, and one **alert** per finding at or above `ALERT_MIN_SEVERITY`.
2. After the database commit, the API pushes the alert id onto a Redis list.
3. The worker blocks on that list, loads the alert from PostgreSQL, "delivers" it, and marks it
   `delivered`. The dashboard polls and shows the alert move from *Waiting to send* to *Sent*.

## Run it

**With Docker** (API, worker, PostgreSQL and Redis):

```bash
docker compose up --build
# dashboard: http://localhost:8000    API docs: http://localhost:8000/docs
```

**Without Docker** (SQLite and an in-process queue, nothing else to install):

```bash
make install
make run          # http://localhost:8000
make test
```

To run the worker locally you need Redis: set `REDIS_URL` for both processes, then `make run`
in one terminal and `make worker` in another.

## Try it

Upload the images in `samples/` (or any image, renamed):

| File name contains | Hazard | Severity | Alert? |
|---|---|---|---|
| `no-helmet` | Worker without a helmet / ヘルメット未着用 | high | yes |
| `no-harness` | No fall-arrest harness at height | critical | yes |
| `open-edge` | Unprotected edge or opening | critical | yes |
| `under-load` | Worker under a suspended load | critical | yes |
| `cluttered` | Cluttered walkway | medium | no, recorded only |

```bash
curl -F "file=@samples/no-helmet-gate2.jpg" localhost:8000/api/inspections
curl localhost:8000/api/alerts
```

The dashboard has an English / 日本語 switch. The Japanese hazard labels are my own wording and
should be reviewed by a native speaker before any real use.

## API

| Method and path | Purpose |
|---|---|
| `POST /api/inspections` | Upload an image (multipart field `file`). 201 with findings and alerts; 413 if too large; 415 if not an image |
| `GET /api/inspections?limit=20` | Newest first |
| `GET /api/inspections/{id}` | One inspection, or 404 |
| `GET /api/alerts?status=queued\|delivered` | Alerts, newest first |
| `GET /health` | Checks the database and the queue; 503 if either is down |

## Tests and CI

```bash
make test         # 33 tests; SQLite and an in-memory queue, no services needed
```

The same tests run against **real PostgreSQL and Redis** whenever `DATABASE_URL` and
`REDIS_URL` are set, which is how CI runs them. `.github/workflows/ci.yml` has three jobs:

- **lint**: `ruff check` and `ruff format --check`
- **test**: Python 3.11 and 3.12, with Postgres 16 and Redis 7 as service containers, plus coverage
- **docker**: builds the image and smoke-tests `/health` (runs only if lint and test pass)

Dependabot opens weekly update PRs for pip, Docker and GitHub Actions.

## Design decisions

- **The database is the source of truth; the queue only carries an id.** If a message is lost or
  duplicated, the alert row still says what happened. The worker skips alerts that are already
  `delivered`, so a duplicate message cannot notify anyone twice (covered by a test).
- **Enqueue after commit.** The worker can never be told about a row that does not exist yet.
- **API and worker are separate processes from one image.** They scale and fail independently.
- **A failed delivery leaves the alert `queued`** instead of pretending it was sent.
- **Detector and queue are interfaces.** Tests use the in-memory queue and a deterministic
  detector, which keeps them fast; CI also covers the real Redis implementation.
- **Uploads are validated by decoding them as images**, not by trusting the content type, and
  file names are stripped of path components. The dashboard renders everything with
  `textContent`, so a hostile file name cannot inject HTML.

## Known limits and next steps

- **Real detection:** replace the stub with a model; add a confidence threshold and per-site tuning.
- **Lost alerts if Redis is down at upload time:** the alert stays `queued` in the database but
  nothing retries it. The fix is a transactional outbox, or a sweeper that re-enqueues old
  `queued` alerts, plus retries with backoff and a dead-letter list in the worker.
- **Images are not stored.** Add object storage (S3) and keep the key on the inspection.
- **Schema changes:** tables are created at startup; use Alembic migrations in production.
- **No authentication or multi-site model.** Real use needs users, sites, and per-site alert routing.
- **Delivery is a log line.** Swap `log_notifier` in `app/worker.py` for LINE WORKS, Slack or email.
- **Deployment:** compose is for local use. For production I would use managed Postgres and Redis,
  and run the API and worker as separate services (for example ECS Fargate).
- **Observability:** structured logs, metrics (queue depth, alert latency), and tracing.
