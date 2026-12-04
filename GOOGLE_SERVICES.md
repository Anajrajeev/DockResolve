# Google services for DockResolve

## Recommended prototype stack

| Service | Need | DockResolve responsibility |
| --- | --- | --- |
| Firebase Hosting | Required for a Google-hosted web entry point | Serve the static frontend over HTTPS and route `/api/**` to Cloud Run. |
| Cloud Run | Required for the Python API | Run order lookup, voice workflow, draft confirmation, case filing, and supervisor review. |
| Cloud Firestore (Firebase) | Required for shared, persistent cloud data | Store purchase-order snapshots, drafts, discrepancy cases, idempotency keys, line items, and audit events. Use a Firestore transaction for the confirm-and-file operation. |
| Vertex AI Gemini | Required for the generative workflow | Convert a confirmed voice transcript into a structured set of PO line quantities and a short summary. Keep human confirmation before filing. |
| Cloud Speech-to-Text v2 | Recommended for voice input | Transcribe short microphone recordings before sending the transcript to Gemini for structured extraction. |
| Firebase Authentication | Recommended before sharing a public URL | Sign in receivers and supervisors; the API should verify Firebase ID tokens and enforce the supervisor role for review actions. |
| Cloud Build and Artifact Registry | Needed by source-based Cloud Run deployment | Build and store the container image when deploying with `gcloud run deploy --source .`. |
| Cloud Logging | No separate app service setup needed for the prototype | Collect Cloud Run request and application logs. Avoid logging audio or credentials. |

## Services not needed for the current workflow

- Cloud Storage is unnecessary if voice clips are short, processed in memory, and discarded after transcription. Speech-to-Text requires a Cloud Storage URI for some long-audio workflows; keep prototype recordings under one minute and within the synchronous request limit.
- Cloud SQL is unnecessary for this prototype if Firestore documents and transaction boundaries are modeled explicitly. Use deterministic document IDs for idempotency and run all related confirmation writes in one Firestore transaction.
- Secret Manager is unnecessary for the Cloud Run service's Google API access when it uses an attached service identity and Application Default Credentials. Do not deploy service-account key files.
- Firebase Realtime Database is not needed; Firestore is the Firebase database choice for this data model.

## Required setup inputs

1. A Google Cloud project with Firebase enabled.
2. An active billing account or hackathon credit balance linked to that project. Cloud Run and Google Cloud AI APIs require billing configuration; check the billing console before enabling APIs that can incur charges.
3. A Firestore database location selected once for the project. Use the same India region for Firestore and Cloud Run where available; Firestore's location choice is a long-lived project decision.
4. Google Cloud CLI and Firebase CLI authenticated as the same Google account with project permissions.
5. A user-managed Cloud Run service identity with only the roles needed for Firestore, Vertex AI, and Speech-to-Text.

## Local and deployed authentication

- On a developer machine, authenticate with `gcloud auth application-default login` for local Google client libraries.
- On Cloud Run, use the attached service identity. Do not set `GOOGLE_APPLICATION_CREDENTIALS` to a downloaded key on the service.
- Keep project ID, region, and model ID in environment configuration. Do not store tokens or service-account keys in this repository.

## Current status

The existing prototype is still local: it uses SQLite for case state, fictional purchase orders in code, and browser-provided speech input. The Google Cloud services above are the intended deployment architecture; this document does not claim those services are provisioned or connected yet.

## Official documentation

- [Firebase CLI](https://firebase.google.com/docs/cli)
- [Cloud Firestore](https://firebase.google.com/docs/firestore/rtdb-vs-firestore)
- [Firestore server client libraries](https://firebase.google.com/docs/firestore/quickstart-server)
- [Firebase Hosting with Cloud Run](https://firebase.google.com/docs/hosting/cloud-run)
- [Cloud Run service identity](https://cloud.google.com/run/docs/securing/service-identity)
- [Cloud Speech-to-Text setup](https://cloud.google.com/speech-to-text/docs/setup)
- [Cloud Run source deployment](https://cloud.google.com/run/docs/quickstarts/build-and-deploy/deploy-python-service)
