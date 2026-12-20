# SchoolQuality OS — SQAAF workspace MVP

A deployable Flask MVP for a CBSE school's internal SQAAF workflow: assessment workspace, evidence uploads, action tracking and domain-level reporting.

## Deploy to Render
1. Create a GitHub repository and push this project.
2. In Render, choose **New → Blueprint** and select the repository (or create a Python web service).
3. Create a Render PostgreSQL database.
4. Set `DATABASE_URL` on the web service to the database's **internal** connection URL.
5. Set `SECRET_KEY` to a long random secret (Render can generate it).
6. Deploy. The app creates its tables on startup.

If deploying manually: build command `pip install -r requirements.txt`; start command `gunicorn app:app`.

## Local run
```bash
python -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt
python app.py
```
Open http://localhost:5000 and register a school workspace.

## Important product boundaries
- This is an MVP scaffold, not a CBSE product and not CBSE-approved.
- Indicator examples are illustrative starter prompts, not a complete or authoritative reproduction of the current SQAAF framework. Verify the latest official framework and configure all indicators before using this for a real assessment.
- Level 0 means not yet assessed; levels 1–4 are entered by the school. Do not interpret this as an official score or certification.
- Evidence relevance and authenticity require human verification. No AI assessment or automatic compliance claim is made.
- SQLite is for local testing only. Use PostgreSQL on Render.
- Render's local filesystem is ephemeral. Uploaded files may be lost on redeploy/restart. For production, replace local upload storage with private object storage (e.g. S3/R2), add backups, access controls and malware scanning.
- Before handling real school/student data, add role-based access, CSRF protection, audit logs, encryption, retention controls, consent and a privacy/security review. Avoid uploading student personal data to this MVP.
