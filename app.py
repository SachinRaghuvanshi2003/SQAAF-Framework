import io
import os
import secrets
import uuid
from datetime import date, datetime
from functools import lru_cache

import boto3
from botocore.exceptions import BotoCoreError, ClientError
from flask import (
    Flask, abort, flash, redirect, render_template, request, send_file,
    session, url_for,
)
from flask_sqlalchemy import SQLAlchemy
from sqlalchemy import inspect, text
from werkzeug.security import check_password_hash, generate_password_hash
from werkzeug.utils import secure_filename

app = Flask(__name__)
database_url = os.environ.get("DATABASE_URL", "sqlite:///schoolquality.db")
if database_url.startswith("postgres://"):
    database_url = database_url.replace("postgres://", "postgresql+psycopg://", 1)
elif database_url.startswith("postgresql://"):
    database_url = database_url.replace("postgresql://", "postgresql+psycopg://", 1)

app.config.update(
    SECRET_KEY=os.environ.get("SECRET_KEY", "change-this-before-production"),
    SQLALCHEMY_DATABASE_URI=database_url,
    SQLALCHEMY_TRACK_MODIFICATIONS=False,
    MAX_CONTENT_LENGTH=12 * 1024 * 1024,
    SESSION_COOKIE_HTTPONLY=True,
    SESSION_COOKIE_SAMESITE="Lax",
    SESSION_COOKIE_SECURE=bool(os.environ.get("RENDER") or os.environ.get("FORCE_HTTPS")),
)
db = SQLAlchemy(app)

UPLOAD_DIR = os.path.join(app.root_path, "uploads")
os.makedirs(UPLOAD_DIR, exist_ok=True)
S3_BUCKET = os.environ.get("S3_BUCKET", "").strip()
ALLOWED = {"pdf", "png", "jpg", "jpeg", "doc", "docx", "xls", "xlsx", "ppt", "pptx", "txt"}

DOMAINS = [
    "Curriculum, Pedagogy & Assessment", "Infrastructure", "Human Resources",
    "Inclusive Practices", "Management & Governance", "Leadership",
    "Beneficiary Satisfaction",
]
INDICATORS = [
    ("Curriculum, Pedagogy & Assessment", "Curriculum planning and implementation", "Curriculum plans, academic calendar, subject plans"),
    ("Curriculum, Pedagogy & Assessment", "Student assessment and learning outcomes", "Assessment policy, sample assessments, analysis of learning outcomes"),
    ("Infrastructure", "Learning spaces and facilities", "Facility inventory, maintenance records, photographs"),
    ("Infrastructure", "Safety, health and accessibility", "Safety audits, emergency plans, accessibility records"),
    ("Human Resources", "Staff qualifications and deployment", "Staff roster, qualification records, role descriptions"),
    ("Human Resources", "Professional development", "Training calendar, attendance, feedback and impact records"),
    ("Inclusive Practices", "Support for diverse learning needs", "Support plans, accessibility arrangements, intervention records"),
    ("Management & Governance", "Policies and administrative processes", "Approved policies, meeting minutes, process records"),
    ("Leadership", "School vision and improvement leadership", "Strategic plan, review minutes, improvement targets"),
    ("Beneficiary Satisfaction", "Stakeholder feedback and response", "Parent/student feedback, analysis, action taken"),
]


class School(db.Model):
    id = db.Column(db.Integer, primary_key=True)
    name = db.Column(db.String(180), nullable=False)
    join_code = db.Column(db.String(24), unique=True, nullable=False, index=True)
    created_at = db.Column(db.DateTime, default=datetime.utcnow, nullable=False)


class User(db.Model):
    id = db.Column(db.Integer, primary_key=True)
    name = db.Column(db.String(120), nullable=False)
    email = db.Column(db.String(160), unique=True, nullable=False)
    password_hash = db.Column(db.String(255), nullable=False)
    # Kept for compatibility and display; school_id is the tenant key.
    school = db.Column(db.String(180), nullable=False)
    school_id = db.Column(db.Integer, db.ForeignKey("school.id"), nullable=True, index=True)
    role = db.Column(db.String(40), default="Staff", nullable=False)


class Assessment(db.Model):
    id = db.Column(db.Integer, primary_key=True)
    school_id = db.Column(db.Integer, db.ForeignKey("school.id"), nullable=True, index=True)
    user_id = db.Column(db.Integer, db.ForeignKey("user.id"), nullable=False, index=True)
    domain = db.Column(db.String(120), nullable=False)
    indicator = db.Column(db.String(180), nullable=False)
    level = db.Column(db.Integer, default=0)
    notes = db.Column(db.Text, default="")
    updated_at = db.Column(db.DateTime, default=datetime.utcnow, onupdate=datetime.utcnow)


class Evidence(db.Model):
    id = db.Column(db.Integer, primary_key=True)
    school_id = db.Column(db.Integer, db.ForeignKey("school.id"), nullable=True, index=True)
    user_id = db.Column(db.Integer, db.ForeignKey("user.id"), nullable=False, index=True)
    filename = db.Column(db.String(255), nullable=False)
    # S3 keys are stored here when storage_backend == "s3"; legacy local names remain valid.
    stored_name = db.Column(db.String(512), nullable=False)
    storage_backend = db.Column(db.String(20), nullable=False, default="local")
    content_type = db.Column(db.String(120), default="application/octet-stream")
    file_data = db.Column(db.LargeBinary, nullable=True)
    domain = db.Column(db.String(120), nullable=False)
    indicator = db.Column(db.String(180), default="")
    description = db.Column(db.Text, default="")
    uploaded_at = db.Column(db.DateTime, default=datetime.utcnow)


class Task(db.Model):
    id = db.Column(db.Integer, primary_key=True)
    school_id = db.Column(db.Integer, db.ForeignKey("school.id"), nullable=True, index=True)
    user_id = db.Column(db.Integer, db.ForeignKey("user.id"), nullable=False, index=True)
    title = db.Column(db.String(180), nullable=False)
    domain = db.Column(db.String(120), nullable=False)
    owner = db.Column(db.String(120), default="Unassigned")
    due_date = db.Column(db.Date, nullable=True)
    status = db.Column(db.String(30), default="Pending")
    priority = db.Column(db.String(20), default="Medium")


@lru_cache(maxsize=1)
def s3_client():
    """Return an S3-compatible client (AWS S3 or Cloudflare R2)."""
    endpoint = os.environ.get("S3_ENDPOINT_URL") or None
    region = os.environ.get("AWS_DEFAULT_REGION") or "us-east-1"
    return boto3.client("s3", endpoint_url=endpoint, region_name=region)


class StorageConfigurationError(RuntimeError):
    pass


def save_evidence_upload(file_storage, school_id, safe_filename):
    """Use private S3/R2 when configured; otherwise persist the file in PostgreSQL."""
    object_key = f"schools/{school_id}/evidence/{uuid.uuid4().hex}/{safe_filename}"
    content_type = file_storage.mimetype or "application/octet-stream"
    if S3_BUCKET:
        s3_client().upload_fileobj(
            file_storage.stream,
            S3_BUCKET,
            object_key,
            ExtraArgs={"ContentType": content_type},
        )
        return "s3", object_key, None, content_type

    # Database-backed file storage survives hosts that erase local files on redeploy.
    # Keep uploads small because free PostgreSQL plans have limited database capacity.
    return "database", object_key, file_storage.read(), content_type


def send_evidence_file(item):
    if item.storage_backend == "database":
        if item.file_data is None:
            abort(404, description="Evidence file data is missing.")
        return send_file(
            io.BytesIO(item.file_data),
            as_attachment=True,
            download_name=item.filename,
            mimetype=item.content_type or "application/octet-stream",
        )

    if item.storage_backend == "s3":
        if not S3_BUCKET:
            abort(503, description="Evidence object storage is not configured.")
        try:
            result = s3_client().get_object(Bucket=S3_BUCKET, Key=item.stored_name)
            payload = io.BytesIO(result["Body"].read())
        except (BotoCoreError, ClientError) as exc:
            app.logger.exception("Unable to retrieve evidence object %s", item.stored_name)
            abort(404, description="Evidence file could not be retrieved.") from exc
        return send_file(
            payload,
            as_attachment=True,
            download_name=item.filename,
            mimetype=result.get("ContentType", "application/octet-stream"),
        )

    target = os.path.realpath(os.path.join(UPLOAD_DIR, *item.stored_name.split("/")))
    root = os.path.realpath(UPLOAD_DIR) + os.sep
    if not target.startswith(root) or not os.path.isfile(target):
        abort(404, description="Evidence file is no longer available in local storage.")
    return send_file(target, as_attachment=True, download_name=item.filename)


def make_join_code():
    return secrets.token_hex(6).upper()


def current_user():
    user_id = session.get("user_id")
    return db.session.get(User, user_id) if user_id else None


def current_school_id():
    user = current_user()
    if not user or not user.school_id:
        abort(403)
    return user.school_id


@app.context_processor
def inject_globals():
    user = current_user()
    school = db.session.get(School, user.school_id) if user and user.school_id else None
    return {"current_user": user, "current_school": school, "domains": DOMAINS}


@app.before_request
def require_login():
    public = {"login", "register", "static", "healthz"}
    if request.endpoint and request.endpoint not in public and not session.get("user_id"):
        return redirect(url_for("login"))


@app.get("/healthz")
def healthz():
    return {"status": "ok"}


def seed_workspace(school_id, user_id):
    # A school has one shared assessment and action workspace, not one per login.
    if Assessment.query.filter_by(school_id=school_id).count() == 0:
        for domain, indicator, hint in INDICATORS:
            db.session.add(Assessment(
                school_id=school_id,
                user_id=user_id,
                domain=domain,
                indicator=indicator,
                level=0,
                notes="Suggested evidence: " + hint,
            ))
    if Task.query.filter_by(school_id=school_id).count() == 0:
        db.session.add(Task(
            school_id=school_id,
            user_id=user_id,
            title="Nominate domain coordinators",
            domain="Leadership",
            owner="Principal",
            priority="High",
        ))
    db.session.commit()


@app.route("/")
def index():
    school_id = current_school_id()
    total = Assessment.query.filter_by(school_id=school_id).count()
    assessed = Assessment.query.filter_by(school_id=school_id).filter(Assessment.level > 0).count()
    evidence = Evidence.query.filter_by(school_id=school_id).count()
    pending = Task.query.filter_by(school_id=school_id).filter(Task.status != "Completed").count()
    avg = (
        db.session.query(db.func.avg(Assessment.level))
        .filter(Assessment.school_id == school_id, Assessment.level > 0)
        .scalar() or 0
    )
    recent = Evidence.query.filter_by(school_id=school_id).order_by(Evidence.uploaded_at.desc()).limit(5).all()
    tasks = Task.query.filter_by(school_id=school_id).order_by(Task.due_date.asc()).limit(5).all()
    return render_template(
        "dashboard.html", total=total, assessed=assessed, evidence=evidence,
        pending=pending, avg=round(avg, 1), recent=recent, tasks=tasks,
    )


@app.route("/register", methods=["GET", "POST"])
def register():
    if request.method == "POST":
        name = request.form.get("name", "").strip()
        email = request.form.get("email", "").strip().lower()
        password = request.form.get("password", "")
        school_name = request.form.get("school", "").strip()
        join_code = request.form.get("join_code", "").strip().upper()

        if not all([name, email, password]):
            flash("Please complete your name, email and password.", "error")
        elif len(password) < 10:
            flash("Use a password with at least 10 characters.", "error")
        elif User.query.filter_by(email=email).first():
            flash("An account with that email already exists.", "error")
        elif join_code and not School.query.filter_by(join_code=join_code).first():
            flash("That school invitation code is not valid.", "error")
        elif not join_code and not school_name:
            flash("Enter your school name or use an invitation code to join a school.", "error")
        else:
            if join_code:
                school = School.query.filter_by(join_code=join_code).first()
                role = "Staff"
            else:
                school = School(name=school_name, join_code=make_join_code())
                db.session.add(school)
                db.session.flush()
                role = "School Admin"

            user = User(
                name=name,
                email=email,
                password_hash=generate_password_hash(password),
                school=school.name,
                school_id=school.id,
                role=role,
            )
            db.session.add(user)
            db.session.commit()
            session.clear()
            session["user_id"] = user.id
            seed_workspace(school.id, user.id)
            flash("Your school workspace is ready.", "success")
            return redirect(url_for("index"))
    return render_template("register.html")


@app.route("/login", methods=["GET", "POST"])
def login():
    if request.method == "POST":
        user = User.query.filter_by(email=request.form.get("email", "").strip().lower()).first()
        if user and check_password_hash(user.password_hash, request.form.get("password", "")):
            session.clear()
            session["user_id"] = user.id
            return redirect(url_for("index"))
        flash("Email or password is incorrect.", "error")
    return render_template("login.html")


@app.route("/logout")
def logout():
    session.clear()
    return redirect(url_for("login"))


@app.route("/assessment", methods=["GET", "POST"])
def assessment():
    school_id = current_school_id()
    if request.method == "POST":
        for item in Assessment.query.filter_by(school_id=school_id).all():
            raw = request.form.get(f"level_{item.id}", "0")
            item.level = max(0, min(4, int(raw))) if raw.isdigit() else 0
            item.notes = request.form.get(f"notes_{item.id}", "").strip()
        db.session.commit()
        flash("Assessment saved for your school.", "success")
        return redirect(url_for("assessment"))
    items = Assessment.query.filter_by(school_id=school_id).order_by(Assessment.domain, Assessment.id).all()
    return render_template("assessment.html", items=items)


@app.route("/evidence", methods=["GET", "POST"])
def evidence():
    school_id = current_school_id()
    if request.method == "POST":
        file = request.files.get("file")
        domain = request.form.get("domain", "")
        if not file or not file.filename:
            flash("Choose a file to upload.", "error")
        elif domain not in DOMAINS:
            flash("Choose a valid SQAAF domain.", "error")
        elif "." not in file.filename or file.filename.rsplit(".", 1)[1].lower() not in ALLOWED:
            flash("That file type is not allowed.", "error")
        else:
            original = secure_filename(file.filename) or "evidence"
            try:
                backend, stored_name, file_data, content_type = save_evidence_upload(file, school_id, original)
                db.session.add(Evidence(
                    school_id=school_id,
                    user_id=session["user_id"],
                    filename=original,
                    stored_name=stored_name,
                    storage_backend=backend,
                    content_type=content_type,
                    file_data=file_data,
                    domain=domain,
                    indicator=request.form.get("indicator", "").strip(),
                    description=request.form.get("description", "").strip(),
                ))
                db.session.commit()
                flash("Evidence uploaded. A staff member should verify its relevance and authenticity.", "success")
            except StorageConfigurationError as exc:
                db.session.rollback()
                flash(str(exc), "error")
            except (BotoCoreError, ClientError):
                db.session.rollback()
                app.logger.exception("Evidence upload failed")
                flash("Evidence storage failed. Check the S3/R2 configuration and try again.", "error")
        return redirect(url_for("evidence"))
    items = Evidence.query.filter_by(school_id=school_id).order_by(Evidence.uploaded_at.desc()).all()
    return render_template("evidence.html", items=items, indicators=INDICATORS)


@app.route("/evidence/<int:item_id>/download")
def download_evidence(item_id):
    item = Evidence.query.filter_by(id=item_id, school_id=current_school_id()).first_or_404()
    return send_evidence_file(item)


@app.route("/tasks", methods=["GET", "POST"])
def tasks():
    school_id = current_school_id()
    if request.method == "POST":
        title = request.form.get("title", "").strip()
        domain = request.form.get("domain", "")
        if title and domain in DOMAINS:
            due = request.form.get("due_date")
            db.session.add(Task(
                school_id=school_id,
                user_id=session["user_id"],
                title=title,
                domain=domain,
                owner=request.form.get("owner", "Unassigned").strip() or "Unassigned",
                due_date=date.fromisoformat(due) if due else None,
                priority=request.form.get("priority", "Medium"),
            ))
            db.session.commit()
            flash("Action item created.", "success")
        else:
            flash("Enter a task title and valid domain.", "error")
        return redirect(url_for("tasks"))
    items = Task.query.filter_by(school_id=school_id).order_by(Task.status, Task.due_date.asc()).all()
    return render_template("tasks.html", items=items)


@app.route("/tasks/<int:item_id>/status", methods=["POST"])
def update_task(item_id):
    item = Task.query.filter_by(id=item_id, school_id=current_school_id()).first_or_404()
    requested_status = request.form.get("status", "Pending")
    item.status = requested_status if requested_status in {"Pending", "In progress", "Completed"} else "Pending"
    db.session.commit()
    flash("Task status updated.", "success")
    return redirect(url_for("tasks"))


@app.route("/reports")
def reports():
    school_id = current_school_id()
    rows = []
    for domain in DOMAINS:
        items = Assessment.query.filter_by(school_id=school_id, domain=domain).all()
        scored = [x.level for x in items if x.level > 0]
        rows.append({
            "domain": domain,
            "count": len(items),
            "assessed": len(scored),
            "avg": round(sum(scored) / len(scored), 1) if scored else 0,
        })
    return render_template(
        "reports.html",
        rows=rows,
        evidence_count=Evidence.query.filter_by(school_id=school_id).count(),
        task_count=Task.query.filter_by(school_id=school_id).count(),
    )


def upgrade_legacy_tenant_schema():
    """Idempotently upgrade databases created by the earlier single-user schema."""
    db.create_all()
    additions = {
        "user": {"school_id": "INTEGER REFERENCES school(id)"},
        "assessment": {"school_id": "INTEGER REFERENCES school(id)"},
        "evidence": {
            "school_id": "INTEGER REFERENCES school(id)",
            "storage_backend": "VARCHAR(20) NOT NULL DEFAULT 'local'",
            "content_type": "VARCHAR(120) DEFAULT 'application/octet-stream'",
            "file_data": "BYTEA" if db.engine.dialect.name == "postgresql" else "BLOB",
        },
        "task": {"school_id": "INTEGER REFERENCES school(id)"},
    }
    with db.engine.begin() as connection:
        inspector = inspect(connection)
        existing_tables = set(inspector.get_table_names())
        for table, columns in additions.items():
            if table not in existing_tables:
                continue
            existing_columns = {column["name"] for column in inspect(connection).get_columns(table)}
            for column, ddl in columns.items():
                if column not in existing_columns:
                    connection.execute(text(f'ALTER TABLE "{table}" ADD COLUMN "{column}" {ddl}'))
        for table in ("user", "assessment", "evidence", "task"):
            if table in existing_tables and "school_id" in {c["name"] for c in inspect(connection).get_columns(table)}:
                connection.execute(text(f'CREATE INDEX IF NOT EXISTS "ix_{table}_school_id" ON "{table}" ("school_id")'))

    # Give every pre-existing login its own tenant. This is deliberately conservative:
    # schools are not merged based only on matching display names.
    for user in User.query.order_by(User.id).all():
        if not user.school_id:
            school = School(name=user.school or "School workspace", join_code=make_join_code())
            db.session.add(school)
            db.session.flush()
            user.school_id = school.id
        for model in (Assessment, Evidence, Task):
            model.query.filter_by(user_id=user.id, school_id=None).update(
                {"school_id": user.school_id}, synchronize_session=False
            )
    db.session.commit()


@app.cli.command("init-db")
def init_db():
    upgrade_legacy_tenant_schema()
    print("Database schema is ready.")


@app.cli.command("migrate-local-uploads-to-database")
def migrate_local_uploads_to_database():
    """Move accessible legacy local uploads into the persistent database."""
    moved = 0
    missing = 0
    for item in Evidence.query.filter_by(storage_backend="local").all():
        source = os.path.realpath(os.path.join(UPLOAD_DIR, *item.stored_name.split("/")))
        root = os.path.realpath(UPLOAD_DIR) + os.sep
        if not source.startswith(root) or not os.path.isfile(source):
            missing += 1
            continue
        with open(source, "rb") as stream:
            item.file_data = stream.read()
        item.content_type = item.content_type or "application/octet-stream"
        item.storage_backend = "database"
        item.stored_name = f"database/{item.school_id}/{uuid.uuid4().hex}/{item.filename}"
        moved += 1
        if moved % 25 == 0:
            db.session.commit()
    db.session.commit()
    print(f"Moved {moved} files into the database; {missing} local files were not found.")


@app.cli.command("migrate-uploads-to-s3")
def migrate_uploads_to_s3():
    """Move existing local evidence files to the configured private S3/R2 bucket."""
    import click

    if not S3_BUCKET:
        raise click.ClickException("Set S3_BUCKET and AWS/R2 credentials before running this command.")
    moved = 0
    missing = 0
    for item in Evidence.query.filter_by(storage_backend="local").all():
        source = os.path.realpath(os.path.join(UPLOAD_DIR, *item.stored_name.split("/")))
        root = os.path.realpath(UPLOAD_DIR) + os.sep
        if not source.startswith(root) or not os.path.isfile(source):
            missing += 1
            continue
        key = f"schools/{item.school_id}/evidence/migrated-{uuid.uuid4().hex}/{os.path.basename(source)}"
        with open(source, "rb") as stream:
            s3_client().upload_fileobj(stream, S3_BUCKET, key, ExtraArgs={"ContentType": "application/octet-stream"})
        item.stored_name = key
        item.storage_backend = "s3"
        moved += 1
        if moved % 50 == 0:
            db.session.commit()
    db.session.commit()
    print(f"Moved {moved} files to object storage; {missing} local files were not found.")


with app.app_context():
    upgrade_legacy_tenant_schema()


if __name__ == "__main__":
    app.run(host="0.0.0.0", port=int(os.environ.get("PORT", 5000)), debug=False)
