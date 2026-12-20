# SchoolQuality OS — SQAAF workspace MVP

A Flask application for a school's internal SQAAF workflow: school-shared assessment, private evidence storage, improvement actions and domain-level reporting.

## Run locally

```bash
python -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt
python app.py
```

Open http://localhost:5000 and create a school workspace. The first registrant becomes **School Admin**. Other staff can join the same workspace using the invitation code shown to the school admin on the overview page. Assessment entries, evidence records and action items are shared at school level.

## Deploy on Render

1. Create a Render PostgreSQL database and connect its **internal** connection URL as `DATABASE_URL`.
2. Set `SECRET_KEY` to a long random value.
3. Create a **private** S3-compatible bucket in AWS S3 or Cloudflare R2. Keep public access disabled.
4. Configure these web-service environment variables:
   - `S3_BUCKET`: bucket name.
   - `AWS_ACCESS_KEY_ID` and `AWS_SECRET_ACCESS_KEY`: credentials restricted to this bucket and its objects.
   - `AWS_DEFAULT_REGION`: AWS region (for Cloudflare R2, use `auto`).
   - `S3_ENDPOINT_URL`: leave unset for AWS S3; for R2 use `https://<account-id>.r2.cloudflarestorage.com`.
5. Create a Render web service from this repository using the included `render.yaml`, or configure build command `pip install -r requirements.txt` and start command `gunicorn --preload app:app`.

The app runs an idempotent schema upgrade before Gunicorn workers start. The upgrade adds school tenant IDs to the earlier schema and backfills existing rows. Each pre-existing user is assigned a separate school workspace to avoid accidentally combining unrelated accounts with matching school names. Existing users can later share their workspace invitation code with colleagues.

## Existing local uploads

The old deployment may have evidence files on its local filesystem. After configuring the same persistent volume or local upload directory and S3/R2 credentials, run:

```bash
flask --app app migrate-uploads-to-s3
```

The command moves available local files to the private bucket and updates their database records. Files that are already missing from an ephemeral Render filesystem cannot be recovered by the application.

## Storage behavior

- When `S3_BUCKET` is configured, uploads are stored as private S3/R2 objects and downloads are streamed through the authenticated Flask application. No public object URLs are generated.
- On Render, uploads are rejected with a clear configuration message when object storage is not configured; they are never silently written to an ephemeral disk.
- Outside Render, local storage is available for development only.

## Product and data boundaries

- This is independent software, not a CBSE product and not CBSE-approved.
- Indicator examples are illustrative starter prompts, not the complete official SQAAF instrument. Verify the current CBSE framework and configure it before a real assessment.
- Internal levels and progress metrics are not CBSE scores, certifications or predictions.
- Evidence mapping and authenticity require human verification.
- Before onboarding real schools, complete a security/privacy review, define retention and deletion processes, enable database backups, and add stronger administrative controls such as member removal and invitation-code rotation.
