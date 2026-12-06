# DockResolve

DockResolve is a local prototype for voice-first warehouse receiving exceptions. It loads a fictional purchase order, captures received quantities for multiple lines, prepares an exception draft, asks for explicit receiver confirmation, and files one case for supervisor review.

## Run locally

1. Install Python 3.11 or newer.
2. Run `.\Start-DockResolve.ps1` from PowerShell.
3. Open <http://127.0.0.1:8000>.

The first run creates `dockresolve.db` in this folder. Sample records are fictional and remain local. SQLite is built into Python, so no separate database server or package install is needed. The local database stores drafts, filed cases, line items, and audit events; sample purchase orders currently live in the prototype code.

Database commands (run from this folder):

```powershell
python scripts/init_db.py       # Create/update the schema; keeps existing records
python scripts/db_status.py     # Show database path and record counts
python scripts/backup_db.py     # Create a timestamped consistent backup
```

Set `DOCKRESOLVE_DB` before running a command to use a different SQLite file. The database is ignored by Git; scripts and schema setup are included in the repository.

The current app uses fictional orders embedded in the prototype. It does not connect to an external WMS or ERP. The planned Google-hosted stack and service responsibilities are documented in [GOOGLE_SERVICES.md](GOOGLE_SERVICES.md); those services are not yet provisioned or connected.

## Workflow and safety

- Enter quantities by hand or use browser speech input when available.
- Review every discrepancy line and optional note before filing.
- A confirmed draft creates a case and its line items within one SQLite `BEGIN IMMEDIATE` transaction.
- The draft has a unique case constraint and a unique idempotency key. Replaying the same key returns its existing case. A different key cannot file that draft a second time.
- The receiver action never changes inventory. A supervisor can mark a case reviewed or rejected.
- Every draft, filed case, and review decision writes an audit event.

The local start script binds to `127.0.0.1`. The server defaults to `0.0.0.0` for Cloud Run and uses the `PORT` environment variable provided by the platform. It is a development prototype with no user authentication or multi-user access control. The browser voice button uses available Web Speech recognition and reports when the browser lacks that feature. It does not represent verified Hindi, Hinglish, noisy warehouse, numeric accuracy, or latency performance. The Google Cloud architecture is a planned next step; Gemini processing and cloud speech transcription are not connected yet.

## Deploy the prototype to Cloud Run

From the repository root, deploy with the Google Cloud CLI:

```powershell
gcloud run deploy dockresolve --source . --region asia-south1
```

The root `Procfile` explicitly starts `server.py`; this is required because the Python buildpack does not infer the entrypoint from that filename. The server listens on `0.0.0.0` and honors Cloud Run's `PORT`.

This deployment is only suitable for a private/demo prototype: the app has no authentication, and its SQLite database is stored on the container's ephemeral, instance-local filesystem. Data is not durable or shared across Cloud Run instances. Do not make it public or use it for production records; use the planned authenticated service and persistent Firestore design first.

## Measure per receipt economics

The overview deliberately leaves cloud cost blank. Connect billing export data before calculating a measured figure. For each pilot window, record successful cases, failed attempts, model usage and cloud service spend. Divide eligible pilot spend by filed receipts, and report which fixed and licensing costs are excluded. Capture baseline and assisted task time using comparable receipts before making a savings claim.

## Main files

- `server.py`: local API, SQLite transactions, and fictional sample records.
- `web/`: receiving workflow and supervisor queue.
- `.env.example`: local server settings and Google Cloud deployment placeholders.
- `scripts/`: local SQLite initialization, status, and backup commands.
- `GOOGLE_SERVICES.md`: Google-only target service map and setup requirements.
