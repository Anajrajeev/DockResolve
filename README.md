# DockResolve

Voice-first warehouse receiving exceptions, built for the **Build with Google Gemini** hackathon (PS 02, Voice-Driven Agentic Workflow Automation) by team **G Stop**.

**Live prototype:** https://dockresolve.web.app (fictional data only, no login)

When a delivery arrives short or over, the dock associate says what arrived. Gemini turns the spoken report into structured counts, the associate confirms, and DockResolve files exactly one exception case for supervisor review. The receiver action never changes inventory.

## How it works

```
Chrome speech recognition (browser)
            |  transcript
            v
Firebase Hosting (dockresolve.web.app)
            |  forwards every request
            v
Cloud Run: docker-web (nginx, static frontend, forwards /api/*)
            |
            v
Cloud Run: docker-api (Python)  --->  Gemini on Vertex AI (voice parsing)
            |
            v
        Firestore (drafts, cases, idempotency keys, audit events)
```

1. **Speech to text:** the browser's built-in speech recognition (`hi-IN`) transcribes the associate. Gemini is not involved in this step.
2. **Understanding:** the backend sends the transcript and the purchase order to Gemini (`gemini-3.8-flash` on Vertex AI). Gemini replies in a fixed JSON schema with the order and per-item received counts. It is also instructed to work out the received count from the expected quantity when only a shortage or excess is stated.
3. **Validation:** the backend never trusts the model output. Every item must exist on the purchase order, quantities must be finite and in range, and conflicting counts for the same item are dropped and flagged. Anything unclear is flagged for the associate to enter manually, never guessed.
4. **Draft, confirm, review:** the associate reviews every discrepancy line, confirms, and one case is filed. A supervisor marks it reviewed or rejected.

## Google Cloud services

| Service | What it does here | Advantage |
|---|---|---|
| Gemini on Vertex AI | Turns the transcribed report into validated counts | Understands free-form phrasing, including Hinglish in our manual tests, and returns structured JSON |
| Cloud Run (two services) | Runs the frontend (`docker-web`) and backend (`docker-api`) separately | Scales to zero, so cost follows usage |
| Firestore | Stores drafts, cases, idempotency keys and the audit trail | Transactions prevent duplicate filing |
| Firebase Hosting | Serves `dockresolve.web.app` | Free HTTPS (the microphone needs a secure page) and a clean URL |
| Cloud Build and Artifact Registry | Build and store container images from source | One command to ship |
| Service account (`dockresolve-api`) | Gives the backend its identity | No API keys or passwords in the code |

## Workflow and safety

- **Draft:** quantities are validated, only discrepancy lines are kept, and the draft and its audit event are written in one Firestore transaction.
- **Confirm:** one transaction reads the idempotency key and the draft, then creates the case, records the key, marks the draft filed and writes the audit event. The case ID is derived from the draft ID, so a draft can only ever produce one case.
- **Retries:** replaying the same key returns the existing case (`replayed: true`). A different key for an already filed draft is rejected, and so is reusing a key for another draft.
- **Review:** a transaction checks that the case is still awaiting review before recording the decision, so it can't be decided twice.
- **Audit:** every draft, filed case and review decision writes an audit event.

## Data model

| Collection | Contents |
|---|---|
| `drafts` | Discrepancy lines (embedded) and status `draft` or `filed` |
| `cases` | Filed case with embedded lines and variance, status `awaiting_review`, `reviewed` or `rejected` |
| `idempotency` | One document per confirmation key, pointing to its draft and case |
| `audit_events` | Append-only record of every action |

Purchase orders are fictional sample data defined in `server.py` (`SAMPLE_ORDERS`).

## Planned: connecting a WMS or ERP

Not implemented yet. Orders are read through one lookup layer (`get_order`, the order list endpoint and the voice-parsing path), which is where an external system would plug in:

1. Replace the sample order lookup with a call to the ERP or WMS.
2. Give Gemini that lookup as a tool via function calling, so a worker can just name the purchase order or supplier and Gemini fetches it.
3. On supervisor approval, post the exception back to the ERP, reusing the idempotency key so retries can't double-post.

## Run locally

Local runs use the real Firestore database and Vertex AI of the configured project.

1. Install Python 3.11 or newer.
2. `pip install -r requirements.txt`
3. `gcloud auth application-default login` (the account needs Firestore and Vertex AI access).
4. `python server.py`, then open http://127.0.0.1:8000.

To avoid writing to the live data, set `GOOGLE_CLOUD_PROJECT` to a test project first.

| Variable | Default | Use |
|---|---|---|
| `HOST` | `127.0.0.1` | Set to `0.0.0.0` in containers (the Dockerfile does) |
| `PORT` | `8000` | Cloud Run sets this automatically |
| `GOOGLE_CLOUD_PROJECT` | `dockresolve-516817` | Project for Firestore and Vertex AI |
| `GOOGLE_CLOUD_LOCATION` | `global` | Vertex AI location |
| `GEMINI_MODEL` | `gemini-3.8-flash` | Model for voice parsing |
| `GEMINI_CALLS_PER_MINUTE` | `20` | In-memory limit per instance on voice-parsing calls |

## Deploy

One-time setup for a project (replace `<PROJECT_ID>`):

```powershell
gcloud services enable run.googleapis.com cloudbuild.googleapis.com artifactregistry.googleapis.com firestore.googleapis.com aiplatform.googleapis.com
gcloud firestore databases create --location=asia-south1
gcloud iam service-accounts create dockresolve-api
gcloud projects add-iam-policy-binding <PROJECT_ID> --member="serviceAccount:dockresolve-api@<PROJECT_ID>.iam.gserviceaccount.com" --role="roles/datastore.user"
gcloud projects add-iam-policy-binding <PROJECT_ID> --member="serviceAccount:dockresolve-api@<PROJECT_ID>.iam.gserviceaccount.com" --role="roles/aiplatform.user"
```

A Firestore database's location can't be changed after creation.

**Backend** (from the repository root):

```powershell
gcloud run deploy docker-api --source . --region asia-south1 --allow-unauthenticated --max-instances 1 --service-account dockresolve-api@<PROJECT_ID>.iam.gserviceaccount.com
```

**Frontend** (nginx forwards `/api/*` to the backend; use the backend hostname without `https://`):

```powershell
gcloud run deploy docker-web --source ./web --region asia-south1 --allow-unauthenticated --set-env-vars "API_HOST=<docker-api hostname>"
```

**Public URL** (Firebase Hosting rewrites everything to `docker-web`; the site ID is set in `hosting/firebase.json`):

```powershell
cd hosting
npx firebase-tools deploy --only hosting --project <PROJECT_ID>
```

The backend's home page returns 404 by design, because it serves the API only. Check it at `/api/health`.

## Demo data

To fill a fresh database with fictional cases through the real draft, confirm and review flow:

```powershell
python scripts/seed_demo.py https://dockresolve.web.app
```

It refuses to run if cases already exist, unless you pass `--force`.

## Known limits

- **No authentication or roles.** Anyone with the link can create and review cases, so use fictional data only. Voice parsing is capped per instance, but that limits cost and doesn't prevent misuse.
- **Sample purchase orders.** No external WMS or ERP is connected yet (see the plan above).
- **Voice quality is only lightly tested.** Hinglish sentences were tried by hand and worked, but accuracy, warehouse noise, numeric accuracy and latency have not been measured, and the browser's speech recognition varies by browser and language.
- **Cost per receipt is not measured yet.** The overview leaves it blank on purpose. To measure it, connect billing export data, record successful cases, failed attempts, model usage and cloud spend for a pilot window, divide eligible spend by filed receipts, and state which fixed and licensing costs are excluded. Measure baseline and assisted task times on comparable receipts before claiming any saving.
- **Dashboard reads every case.** Fine for a demo, so use aggregation queries at scale.
- **Firestore region.** The current database is in `nam5` (United States), not Mumbai.

## Main files

- `server.py`: API, Firestore transactions, Gemini voice parsing and the sample orders.
- `requirements.txt`, `Dockerfile`: backend container.
- `web/`: receiving workflow and supervisor queue, plus its own `Dockerfile` and `default.conf.template` (nginx).
- `hosting/firebase.json`: Firebase Hosting configuration.
- `scripts/seed_demo.py`: fictional demo data.
