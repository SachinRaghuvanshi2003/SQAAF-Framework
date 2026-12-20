import os, uuid
from datetime import datetime, date
from flask import Flask, render_template, request, redirect, url_for, flash, session, send_from_directory
from flask_sqlalchemy import SQLAlchemy
from werkzeug.security import generate_password_hash, check_password_hash
from werkzeug.utils import secure_filename

app = Flask(__name__)
app.config["SECRET_KEY"] = os.environ.get("SECRET_KEY", "change-this-before-production")
app.config["SQLALCHEMY_DATABASE_URI"] = os.environ.get("DATABASE_URL", "sqlite:///schoolquality.db").replace("postgres://", "postgresql://", 1)
app.config["SQLALCHEMY_TRACK_MODIFICATIONS"] = False
app.config["MAX_CONTENT_LENGTH"] = 12 * 1024 * 1024
UPLOAD_DIR = os.path.join(app.root_path, "uploads")
os.makedirs(UPLOAD_DIR, exist_ok=True)
app.config["UPLOAD_FOLDER"] = UPLOAD_DIR
db = SQLAlchemy(app)
ALLOWED = {"pdf", "png", "jpg", "jpeg", "doc", "docx", "xls", "xlsx", "ppt", "pptx", "txt"}

DOMAINS = [
    "Curriculum, Pedagogy & Assessment", "Infrastructure", "Human Resources",
    "Inclusive Practices", "Management & Governance", "Leadership", "Beneficiary Satisfaction"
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
    ("Beneficiary Satisfaction", "Stakeholder feedback and response", "Parent/student feedback, analysis, action taken")
]

class User(db.Model):
    id = db.Column(db.Integer, primary_key=True)
    name = db.Column(db.String(120), nullable=False)
    email = db.Column(db.String(160), unique=True, nullable=False)
    password_hash = db.Column(db.String(255), nullable=False)
    school = db.Column(db.String(180), nullable=False)
    role = db.Column(db.String(40), default="Administrator")

class Assessment(db.Model):
    id = db.Column(db.Integer, primary_key=True)
    user_id = db.Column(db.Integer, db.ForeignKey("user.id"), nullable=False, index=True)
    domain = db.Column(db.String(120), nullable=False)
    indicator = db.Column(db.String(180), nullable=False)
    level = db.Column(db.Integer, default=0)
    notes = db.Column(db.Text, default="")
    updated_at = db.Column(db.DateTime, default=datetime.utcnow, onupdate=datetime.utcnow)

class Evidence(db.Model):
    id = db.Column(db.Integer, primary_key=True)
    user_id = db.Column(db.Integer, db.ForeignKey("user.id"), nullable=False, index=True)
    filename = db.Column(db.String(255), nullable=False)
    stored_name = db.Column(db.String(255), nullable=False)
    domain = db.Column(db.String(120), nullable=False)
    indicator = db.Column(db.String(180), default="")
    description = db.Column(db.Text, default="")
    uploaded_at = db.Column(db.DateTime, default=datetime.utcnow)

class Task(db.Model):
    id = db.Column(db.Integer, primary_key=True)
    user_id = db.Column(db.Integer, db.ForeignKey("user.id"), nullable=False, index=True)
    title = db.Column(db.String(180), nullable=False)
    domain = db.Column(db.String(120), nullable=False)
    owner = db.Column(db.String(120), default="Unassigned")
    due_date = db.Column(db.Date, nullable=True)
    status = db.Column(db.String(30), default="Pending")
    priority = db.Column(db.String(20), default="Medium")

def logged_in():
    return session.get("user_id") is not None

@app.context_processor
def inject_globals():
    return {"current_user": User.query.get(session["user_id"]) if logged_in() else None, "domains": DOMAINS}

@app.before_request
def require_login():
    public = {"login", "register", "static"}
    if request.endpoint and request.endpoint not in public and not logged_in():
        return redirect(url_for("login"))

@app.route("/")
def index():
    if not logged_in(): return redirect(url_for("login"))
    total = Assessment.query.filter_by(user_id=session["user_id"]).count()
    assessed = Assessment.query.filter_by(user_id=session["user_id"]).filter(Assessment.level > 0).count()
    evidence = Evidence.query.filter_by(user_id=session["user_id"]).count()
    pending = Task.query.filter_by(user_id=session["user_id"]).filter(Task.status != "Completed").count()
    avg = db.session.query(db.func.avg(Assessment.level)).filter(Assessment.level > 0).scalar() or 0
    recent = Evidence.query.filter_by(user_id=session["user_id"]).order_by(Evidence.uploaded_at.desc()).limit(5).all()
    tasks = Task.query.filter_by(user_id=session["user_id"]).order_by(Task.due_date.asc()).limit(5).all()
    return render_template("dashboard.html", total=total, assessed=assessed, evidence=evidence, pending=pending, avg=round(avg,1), recent=recent, tasks=tasks)

@app.route("/register", methods=["GET","POST"])
def register():
    if request.method == "POST":
        name=request.form.get("name","").strip(); email=request.form.get("email","").strip().lower()
        password=request.form.get("password",""); school=request.form.get("school","").strip()
        if not all([name,email,password,school]): flash("Please complete every field.", "error")
        elif len(password)<10: flash("Use a password with at least 10 characters.", "error")
        elif User.query.filter_by(email=email).first(): flash("An account with that email already exists.", "error")
        else:
            user=User(name=name,email=email,password_hash=generate_password_hash(password),school=school)
            db.session.add(user); db.session.commit(); session["user_id"]=user.id
            seed_workspace(user.id); flash("Your workspace is ready. Review the sample indicators and replace them with your school's verified assessment.", "success")
            return redirect(url_for("index"))
    return render_template("register.html")

@app.route("/login", methods=["GET","POST"])
def login():
    if request.method=="POST":
        user=User.query.filter_by(email=request.form.get("email","").strip().lower()).first()
        if user and check_password_hash(user.password_hash,request.form.get("password","")):
            session.clear(); session["user_id"]=user.id; return redirect(url_for("index"))
        flash("Email or password is incorrect.", "error")
    return render_template("login.html")

@app.route("/logout")
def logout():
    session.clear(); return redirect(url_for("login"))

def seed_workspace(user_id):
    if Assessment.query.filter_by(user_id=user_id).count()==0:
        for domain, indicator, hint in INDICATORS:
            db.session.add(Assessment(user_id=user_id,domain=domain,indicator=indicator,level=0,notes="Suggested evidence: "+hint))
    if Task.query.filter_by(user_id=user_id).count()==0:
        db.session.add(Task(user_id=user_id,title="Nominate domain coordinators",domain="Leadership",owner="Principal",priority="High"))
    db.session.commit()

@app.route("/assessment", methods=["GET","POST"])
def assessment():
    if request.method=="POST":
        for item in Assessment.query.filter_by(user_id=session["user_id"]).all():
            raw=request.form.get(f"level_{item.id}","0")
            item.level=max(0,min(4,int(raw))) if raw.isdigit() else 0
            item.notes=request.form.get(f"notes_{item.id}","").strip()
        db.session.commit(); flash("Assessment saved.", "success"); return redirect(url_for("assessment"))
    items=Assessment.query.filter_by(user_id=session["user_id"]).order_by(Assessment.domain,Assessment.id).all()
    return render_template("assessment.html", items=items)

@app.route("/evidence", methods=["GET","POST"])
def evidence():
    if request.method=="POST":
        file=request.files.get("file")
        domain=request.form.get("domain","")
        if not file or not file.filename: flash("Choose a file to upload.", "error")
        elif domain not in DOMAINS: flash("Choose a valid SQAAF domain.", "error")
        elif "." not in file.filename or file.filename.rsplit(".",1)[1].lower() not in ALLOWED: flash("That file type is not allowed.", "error")
        else:
            original=secure_filename(file.filename); stored=f"{uuid.uuid4().hex}_{original}"
            file.save(os.path.join(app.config["UPLOAD_FOLDER"],stored))
            db.session.add(Evidence(user_id=session["user_id"],filename=original,stored_name=stored,domain=domain,indicator=request.form.get("indicator",""),description=request.form.get("description","").strip()))
            db.session.commit(); flash("Evidence uploaded. A staff member should verify its relevance and authenticity.", "success")
        return redirect(url_for("evidence"))
    items=Evidence.query.filter_by(user_id=session["user_id"]).order_by(Evidence.uploaded_at.desc()).all()
    return render_template("evidence.html", items=items, indicators=INDICATORS)

@app.route("/evidence/<int:item_id>/download")
def download_evidence(item_id):
    item=Evidence.query.filter_by(id=item_id,user_id=session["user_id"]).first_or_404()
    return send_from_directory(app.config["UPLOAD_FOLDER"],item.stored_name,as_attachment=True,download_name=item.filename)

@app.route("/tasks", methods=["GET","POST"])
def tasks():
    if request.method=="POST":
        title=request.form.get("title","").strip(); domain=request.form.get("domain","")
        if title and domain in DOMAINS:
            due=request.form.get("due_date")
            db.session.add(Task(user_id=session["user_id"],title=title,domain=domain,owner=request.form.get("owner","Unassigned").strip() or "Unassigned",due_date=date.fromisoformat(due) if due else None,priority=request.form.get("priority","Medium")))
            db.session.commit(); flash("Action item created.", "success")
        else: flash("Enter a task title and valid domain.", "error")
        return redirect(url_for("tasks"))
    return render_template("tasks.html", items=Task.query.filter_by(user_id=session["user_id"]).order_by(Task.status,Task.due_date.asc()).all())

@app.route("/tasks/<int:item_id>/status", methods=["POST"])
def update_task(item_id):
    item=Task.query.filter_by(id=item_id,user_id=session["user_id"]).first_or_404()
    item.status=request.form.get("status","Pending") if request.form.get("status") in {"Pending","In progress","Completed"} else "Pending"
    db.session.commit(); flash("Task status updated.", "success"); return redirect(url_for("tasks"))

@app.route("/reports")
def reports():
    rows=[]
    for domain in DOMAINS:
        items=Assessment.query.filter_by(user_id=session["user_id"],domain=domain).all()
        scored=[x.level for x in items if x.level>0]
        rows.append({"domain":domain,"count":len(items),"assessed":len(scored),"avg":round(sum(scored)/len(scored),1) if scored else 0})
    return render_template("reports.html", rows=rows, evidence_count=Evidence.query.filter_by(user_id=session["user_id"]).count(), task_count=Task.query.filter_by(user_id=session["user_id"]).count())

@app.cli.command("init-db")
def init_db():
    db.create_all()
    print("Database tables created.")

with app.app_context():
    db.create_all()

if __name__=="__main__":
    app.run(host="0.0.0.0",port=int(os.environ.get("PORT",5000)),debug=False)
