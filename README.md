# SchoolQuality OS — SQAAF workspace MVP

A Flask application for a school's internal SQAAF workflow: school-shared assessment, private evidence storage, improvement actions and domain-level reporting.

## Deploy free without a credit card (GitHub → EthioDeploy)

EthioDeploy currently advertises a free Flask/Python plan that deploys from GitHub without a payment card. Its published free limits are **one project, 256 MB RAM, 0.5 CPU, a 512 MB managed PostgreSQL or MySQL database, and sleep after 30 minutes without traffic**. A sleeping app wakes on the next request. Its terms say there is no guaranteed uptime SLA, so use it for a prototype/demo and assess the provider before putting real school data there.

1. Sign in at https://ethiodeploy.com/ using GitHub.
2. Create a new project and select this repository.
3. Select branch `feat/schoolquality-os-ui` while testing the PR, or `main` after the PR is merged.
4. Add the managed **PostgreSQL** database add-on. The platform supplies `DATABASE_URL`.
5. Set the start command to `gunicorn --preload app:app`. Keep one Gunicorn worker on the 256 MB plan.
6. Set `SECRET_KEY` to a long random value and set `FORCE_HTTPS=1`.
7. Deploy. The platform rebuilds after pushes to the connected branch and gives the project an HTTPS `.ethiodeploy.app` address.

The application converts the provider's `postgres://` URL to `postgresql+psycopg://`, matching the included psycopg v3 driver.

### Evidence file persistence on the free plan

The host documents that application disk is cleared on each deployment. To avoid losing evidence uploads, the application now stores uploaded file bytes in PostgreSQL by default. The free database is only 512 MB, so this is suitable for small pilot files—not a large document archive. Set `S3_BUCKET`, `AWS_ACCESS_KEY_ID`, `AWS_SECRET_ACCESS_KEY`, `AWS_DEFAULT_REGION` and `S3_ENDPOINT_URL` to use a private S3-compatible bucket instead. Monitor database usage and keep backups.

### Existing uploaded files

If the old deployment's local files are still accessible and the same database has been migrated, run:

```bash
flask --app app migrate-local-uploads-to-database
```

For existing local files that should be moved into S3/R2, configure the S3 variables and run:

```bash
flask --app app migrate-uploads-to-s3
```

Files already erased by an ephemeral hosting provider cannot be recovered.

## Local development

```bash
python -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt
python app.py
```

Open http://localhost:5000 and create a school workspace. The first registrant becomes **School Admin**. Colleagues can join with the invitation code shown on the dashboard. Without `DATABASE_URL`, local development uses SQLite.

## Other hosting

The included `render.yaml` remains available for Render. For Render, set PostgreSQL `DATABASE_URL` and a secure `SECRET_KEY`. To use private S3/R2 storage, also set the S3 environment variables.

## Product and data boundaries

- This is independent software, not a CBSE product and not CBSE-approved.
- Indicator examples are illustrative starter prompts, not the complete official SQAAF instrument. Verify the current CBSE framework and configure it before a real assessment.
- Internal levels and progress metrics are not CBSE scores, certifications or predictions.
- Evidence mapping and authenticity require human verification.
- School-level tenancy is implemented, but fine-grained staff permissions, CSRF protection, audit trails, retention/deletion workflows and a complete security/privacy review are still needed before storing sensitive school/student data.
- Do not use a new/no-SLA free hosting provider for confidential school records without first reviewing its terms, security controls, hosting region, backup process and applicable privacy obligations.
