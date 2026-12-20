# SchoolQuality OS — SQAAF workspace MVP

A Flask application for a school's internal SQAAF workflow: school-shared assessment, private evidence storage, improvement actions and domain-level reporting.

## Zero-cost prototype deployment

The recommended free-tier combination is:

- **Render Free** — runs the Flask web application. It sleeps after 15 minutes without traffic and can take around a minute to wake.
- **Neon Free** — persistent PostgreSQL database. Current free allowance: 1 GB storage and 100 compute-hours per project/month; compute suspends when monthly compute allowance is exhausted and scales to zero when idle.
- **Cloudflare R2 Standard** — private evidence object storage. Current free allowance: 10 GB-month storage, 1 million Class A operations and 10 million Class B operations per month.

Free tiers have limits and providers can change their terms. Usage beyond included allowances may be billable; monitor usage and do not enable automatic upgrades. Render free PostgreSQL is intentionally not used because its free databases expire after 30 days.

### 1. Create the Neon database
1. Create a free Neon project.
2. Copy the PostgreSQL connection string from the Neon dashboard. Use the pooled connection string if offered.
3. Preserve the SSL query parameter (normally `sslmode=require`).

### 2. Create a private Cloudflare R2 bucket
1. Create a Cloudflare account and an R2 Standard bucket.
2. Keep public access disabled.
3. Create an R2 API token/key scoped only to this bucket with object read/write permissions.
4. Note the Account ID, Access Key ID and Secret Access Key. The S3 endpoint is `https://<account-id>.r2.cloudflarestorage.com`.
5. R2 has a free monthly usage allowance, not unlimited free storage. Keep your files and operations within that allowance and review billing/usage settings before activating it.

### 3. Deploy the web service on Render
1. Connect GitHub to Render and create a **Web Service** from this repository.
2. Select branch `feat/schoolquality-os-ui` while testing this PR, or `main` after it is merged.
3. Choose the **Free** instance plan. The included `render.yaml` uses `plan: free`.
4. Build command: `pip install -r requirements.txt`.
5. Start command: `gunicorn --preload app:app`.
6. Set these environment variables:

| Variable | Value |
|---|---|
| `SECRET_KEY` | A long random secret |
| `DATABASE_URL` | Neon PostgreSQL connection string |
| `S3_BUCKET` | Private R2 bucket name |
| `AWS_ACCESS_KEY_ID` | R2 access key ID |
| `AWS_SECRET_ACCESS_KEY` | R2 secret access key |
| `AWS_DEFAULT_REGION` | `auto` |
| `S3_ENDPOINT_URL` | `https://<account-id>.r2.cloudflarestorage.com` |

Render will provide a free `onrender.com` URL. The first request after idle may be slow because the free service sleeps.

## Run locally

```bash
python -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt
python app.py
```

Open http://localhost:5000 and create a school workspace. The first registrant becomes **School Admin**. Other staff can join the same workspace using the invitation code shown on the overview page.

## Existing local uploads

If an earlier deployment has local evidence files that still exist and you can access both those files and the same database, configure R2 credentials and run:

```bash
flask --app app migrate-uploads-to-s3
```

The command moves available local files into the private bucket and updates their database records. Files already lost from an ephemeral Render filesystem cannot be recovered.

## Storage behavior

- With `S3_BUCKET` configured, objects are stored under school-specific keys and downloads are streamed through authenticated Flask routes. Objects are not publicly exposed.
- On Render, uploads are rejected clearly if S3/R2 is not configured; they are never silently written to ephemeral disk.
- Outside Render, local disk storage is available for development only.

## Product and data boundaries

- This is independent software, not a CBSE product and not CBSE-approved.
- Indicator examples are illustrative starter prompts, not the complete official SQAAF instrument. Verify the current CBSE framework and configure it before a real assessment.
- Internal levels and progress metrics are not CBSE scores, certifications or predictions.
- Evidence mapping and authenticity require human verification.
- Before onboarding real schools, complete a security/privacy review, define retention and deletion processes, enable database backups and add stronger administrative controls such as member removal and invitation-code rotation.
