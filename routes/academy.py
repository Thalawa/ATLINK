"""Academy management (academy admin only): colleges, accounts, unified statuses.

The academy admin manages the academy-wide setup but never edits students or
attendance; college data stays with each college admin.
"""
import json
from datetime import datetime, date, timedelta

from flask import Blueprint, render_template, redirect, url_for, jsonify, request, session
from flask_login import login_required, current_user
from sqlalchemy import func

from models import db, College, Student, User, Attendance, Settings
from config import academy_admin_required, STATUSES_CONFIG, get_statuses, is_foreign_country
from csrf import csrf_protect
from routes.api import json_body, VIEW_COLLEGE_KEY

bp = Blueprint("academy", __name__)

MIN_PASSWORD_LENGTH = 6  # same rule as registration / password change
COLLEGE_FIELDS = ("name", "header_line", "director_name", "director_title", "report_title")
COLLEGE_FIELD_MAX = {"name": 100, "header_line": 150, "director_name": 150, "director_title": 150, "report_title": 200}


@bp.route("/academy")
@login_required
def index():
    if not current_user.is_academy_admin():
        return redirect(url_for("api.dashboard"))
    return render_template("academy.html", default_status_codes=list(STATUSES_CONFIG))


@bp.route("/academy/college/<int:college_id>")
@login_required
def view_college(college_id):
    """Open a college's dashboard read-only (academy admin)."""
    if not current_user.is_academy_admin():
        return redirect(url_for("api.dashboard"))
    college = db.get_or_404(College, college_id)
    session[VIEW_COLLEGE_KEY] = college.id
    return redirect(url_for("api.dashboard"))


@bp.route("/academy/college/close")
@login_required
def close_college_view():
    session.pop(VIEW_COLLEGE_KEY, None)
    return redirect(url_for("academy.index"))


def _college_json(college, students=0, users=0):
    data = {f: getattr(college, f) or "" for f in COLLEGE_FIELDS}
    data.update(id=college.id, students=students, users=users)
    return data


def _clean_college_fields(data, require_name):
    """Return (values, error). Strips text fields and enforces column lengths."""
    values = {}
    for field in COLLEGE_FIELDS:
        if field not in data:
            continue
        value = str(data[field] if data[field] is not None else "").strip()
        if len(value) > COLLEGE_FIELD_MAX[field]:
            return None, f"{field} is too long (max {COLLEGE_FIELD_MAX[field]})"
        values[field] = value or None
    if require_name or "name" in values:
        if not values.get("name"):
            return None, "اسم الكلية مطلوب"
    return values, None


@bp.route("/api/academy/colleges", methods=["GET", "POST"])
@login_required
@academy_admin_required
@csrf_protect
def colleges_api():
    if request.method == "POST":
        values, error = _clean_college_fields(json_body(), require_name=True)
        if error:
            return jsonify({"error": error}), 400
        if College.query.filter_by(name=values["name"]).first():
            return jsonify({"error": "توجد كلية بنفس الاسم"}), 400
        college = College(**values)
        db.session.add(college)
        db.session.commit()
        return jsonify(_college_json(college)), 201

    students = dict(db.session.query(Student.college_id, func.count()).group_by(Student.college_id).all())
    users = dict(db.session.query(User.college_id, func.count()).group_by(User.college_id).all())
    return jsonify([_college_json(c, students.get(c.id, 0), users.get(c.id, 0))
                    for c in College.query.order_by(College.id)])


@bp.route("/api/academy/colleges/<int:college_id>", methods=["PUT"])
@login_required
@academy_admin_required
@csrf_protect
def update_college(college_id):
    college = db.get_or_404(College, college_id)
    values, error = _clean_college_fields(json_body(), require_name=False)
    if error:
        return jsonify({"error": error}), 400
    if "name" in values and College.query.filter(College.name == values["name"], College.id != college.id).first():
        return jsonify({"error": "توجد كلية بنفس الاسم"}), 400
    for field, value in values.items():
        setattr(college, field, value)
    db.session.commit()
    return jsonify(_college_json(college))


@bp.route("/api/academy/users", methods=["GET"])
@login_required
@academy_admin_required
def users_api():
    users = User.query.order_by(User.college_id.is_(None).desc(), User.college_id, User.role, User.username).all()
    return jsonify([{
        "id": u.id,
        "username": u.username,
        "email": u.email,
        "role": u.role,
        "college_id": u.college_id,
        "college": u.college.name if u.college else None,
        "must_change_password": not u.password_changed,
    } for u in users])


@bp.route("/api/academy/users/<int:user_id>/reset-password", methods=["POST"])
@login_required
@academy_admin_required
@csrf_protect
def reset_user_password(user_id):
    user = db.get_or_404(User, user_id)
    if user.id == current_user.id:
        return jsonify({"error": "لتغيير كلمة مرورك استخدم «تغيير كلمة المرور»"}), 400
    password = str(json_body().get("password") or "")
    if len(password) < MIN_PASSWORD_LENGTH:
        return jsonify({"error": f"كلمة المرور يجب أن تكون {MIN_PASSWORD_LENGTH} أحرف على الأقل"}), 400
    user.set_password(password)
    user.password_changed = False  # the user must choose their own password at next login
    db.session.commit()
    return jsonify({"message": f"تم تعيين كلمة مرور جديدة للحساب ({user.username}) ويجب تغييرها عند الدخول"})



# --- Daily monitoring (read only) -------------------------------------------
WEEKEND_DAYS = (3, 4)  # Thursday, Friday (date.weekday()); no attendance is taken


def daily_summary(day):
    """Per-college counts for one day, with the same rules as the college daily report:
    a student without a record that day is present; any other status is an infraction.
    Egyptian/foreign split uses config.is_foreign_country (shared with the report page).
    """
    statuses = {**STATUSES_CONFIG, **get_statuses()}
    day_status = dict(db.session.query(Attendance.student_id, Attendance.status)
                      .filter(Attendance.date == day).all())

    def empty():
        return {"total": 0, "present": 0, "infractions": 0, "deductions": 0.0,
                "by_status": {}, "egyptian": {"total": 0, "present": 0}, "foreign": {"total": 0, "present": 0}}

    colleges = College.query.order_by(College.id).all()
    rows = {c.id: dict(empty(), id=c.id, name=c.name) for c in colleges}
    academy = dict(empty(), id=None, name="إجمالي الأكاديمية")

    for student_id, college_id, country in db.session.query(Student.id, Student.college_id, Student.country):
        if college_id not in rows:
            continue
        status = day_status.get(student_id, "present")
        group = "foreign" if is_foreign_country(country) else "egyptian"
        for row in (rows[college_id], academy):
            row["total"] += 1
            row[group]["total"] += 1
            if status == "present":
                row["present"] += 1
                row[group]["present"] += 1
            else:
                row["infractions"] += 1
                row["by_status"][status] = row["by_status"].get(status, 0) + 1
                row["deductions"] += float(statuses.get(status, {}).get("weight", 0) or 0)

    def finish(row):
        row["rate"] = round(row["present"] * 100.0 / row["total"], 1) if row["total"] else None
        row["deductions"] = round(row["deductions"], 2)
        return row

    return {
        "date": day.isoformat(),
        "is_weekend": day.weekday() in WEEKEND_DAYS,
        "statuses": {code: {"ar": info.get("ar", code), "color": info.get("color", "#999999")}
                     for code, info in statuses.items() if code != "present"},
        "colleges": [finish(rows[c.id]) for c in colleges],
        "academy": finish(academy),
    }


@bp.route("/api/academy/daily")
@login_required
@academy_admin_required
def daily_api():
    day_str = request.args.get("date")
    try:
        day = datetime.strptime(day_str, "%Y-%m-%d").date() if day_str else date.today()
    except ValueError:
        return jsonify({"error": "Invalid date format. Use YYYY-MM-DD"}), 400
    return jsonify(daily_summary(day))


# --- Period comparison (read only) -------------------------------------------
MAX_PERIOD_DAYS = 366
DEDUCTION_LEVELS = (("red", 16), ("yellow", 12), ("green", 8))  # same thresholds/colors as the Excel export


def period_summary(start, end):
    """Per-college comparison over study days (weekends excluded), using the same rules
    as the Excel export's "period deductions": no record = present; weekend records ignored.
    Attendance rate is averaged over all study days of the period; days_with_records shows
    how many of them actually have records, so missing days are visible.
    """
    statuses = {**STATUSES_CONFIG, **get_statuses()}
    weight = lambda code: float(statuses.get(code, {}).get("weight", 0) or 0)
    study_days = [start + timedelta(days=i) for i in range((end - start).days + 1)]
    study_days = [d for d in study_days if d.weekday() not in WEEKEND_DAYS]
    study_set = set(study_days)

    students = db.session.query(Student.id, Student.college_id).all()
    college_of = {sid: cid for sid, cid in students}
    records = [(sid, d, st) for sid, d, st in db.session.query(Attendance.student_id, Attendance.date, Attendance.status)
               .filter(Attendance.date >= start, Attendance.date <= end).all() if d in study_set and sid in college_of]

    colleges = College.query.order_by(College.id).all()
    keys = [c.id for c in colleges] + ["academy"]
    names = {c.id: c.name for c in colleges}
    names["academy"] = "إجمالي الأكاديمية"
    totals = {k: 0 for k in keys}
    for sid, cid in students:
        if cid in totals:
            totals[cid] += 1
            totals["academy"] += 1

    infractions = {k: {d: 0 for d in study_days} for k in keys}   # per key, per day
    recorded_days = {k: set() for k in keys}
    by_status = {k: {} for k in keys}
    deductions = {k: 0.0 for k in keys}
    per_student = {}
    for sid, d, st in records:
        cid = college_of[sid]
        if cid not in totals:
            continue
        for k in (cid, "academy"):
            recorded_days[k].add(d)
            if st != "present":
                infractions[k][d] += 1
                by_status[k][st] = by_status[k].get(st, 0) + 1
                deductions[k] += weight(st)
        per_student[sid] = per_student.get(sid, 0.0) + weight(st)

    levels = {k: {name: 0 for name, _ in DEDUCTION_LEVELS} for k in keys}
    for sid, total_w in per_student.items():
        cid = college_of[sid]
        for name, threshold in DEDUCTION_LEVELS:
            if total_w >= threshold:
                for k in (cid, "academy"):
                    levels[k][name] += 1
                break

    def row(k):
        series = [{"date": d.isoformat(),
                   "rate": round((totals[k] - infractions[k][d]) * 100.0 / totals[k], 1) if totals[k] else None}
                  for d in study_days]
        rates = [p["rate"] for p in series if p["rate"] is not None]
        return {
            "id": None if k == "academy" else k,
            "name": names[k],
            "students": totals[k],
            "avg_rate": round(sum(rates) / len(rates), 1) if rates else None,
            "infractions": sum(infractions[k].values()),
            "by_status": by_status[k],
            "deductions": round(deductions[k], 2),
            "levels": levels[k],
            "days_with_records": len(recorded_days[k]),
            "series": series,
        }

    return {
        "start": start.isoformat(),
        "end": end.isoformat(),
        "study_days": len(study_days),
        "statuses": {code: {"ar": info.get("ar", code), "color": info.get("color", "#999999")}
                     for code, info in statuses.items() if code != "present"},
        "colleges": [row(c.id) for c in colleges],
        "academy": row("academy"),
    }


@bp.route("/api/academy/period")
@login_required
@academy_admin_required
def period_api():
    try:
        start = datetime.strptime(request.args.get("start", ""), "%Y-%m-%d").date()
        end = datetime.strptime(request.args.get("end", ""), "%Y-%m-%d").date()
    except ValueError:
        return jsonify({"error": "Invalid date format. Use YYYY-MM-DD"}), 400
    if start > end:
        return jsonify({"error": "Start date must be before end date"}), 400
    if (end - start).days + 1 > MAX_PERIOD_DAYS:
        return jsonify({"error": f"الفترة أطول من {MAX_PERIOD_DAYS} يومًا"}), 400
    return jsonify(period_summary(start, end))


# --- Consolidated daily report (read only) -----------------------------------
REPORT_SETTINGS_KEY = "academy_report"
REPORT_SETTINGS_DEFAULTS = {
    "header_line": "الأكاديمية العسكرية للدراسات العليا والإستراتيجية",
    "title": "التقرير اليومي المجمّع لتمام دارسي الأكاديمية",
    "signature_name": "",
    "signature_title": "",
}
REPORT_SETTINGS_MAX = 200


def load_report_settings():
    row = Settings.query.filter_by(key=REPORT_SETTINGS_KEY).first()
    stored = {}
    if row:
        try:
            stored = json.loads(row.value)
        except (TypeError, ValueError):
            stored = {}
    return {k: str(stored.get(k, default) or "") for k, default in REPORT_SETTINGS_DEFAULTS.items()}


@bp.route("/api/academy/report-settings", methods=["GET", "PUT"])
@login_required
@academy_admin_required
@csrf_protect
def report_settings_api():
    if request.method == "GET":
        return jsonify(load_report_settings())
    data = json_body()
    values = load_report_settings()
    for key in REPORT_SETTINGS_DEFAULTS:
        if key in data:
            value = str(data[key] if data[key] is not None else "").strip()
            if len(value) > REPORT_SETTINGS_MAX:
                return jsonify({"error": f"{key} is too long (max {REPORT_SETTINGS_MAX})"}), 400
            values[key] = value
    row = Settings.query.filter_by(key=REPORT_SETTINGS_KEY).first()
    if row is None:
        row = Settings(key=REPORT_SETTINGS_KEY, value="{}")
        db.session.add(row)
    row.value = json.dumps(values, ensure_ascii=False)
    db.session.commit()
    return jsonify(values)


@bp.route("/api/academy/daily-report")
@login_required
@academy_admin_required
def daily_report_api():
    """Daily summary + the list of students with an infraction, per college."""
    day_str = request.args.get("date")
    try:
        day = datetime.strptime(day_str, "%Y-%m-%d").date() if day_str else date.today()
    except ValueError:
        return jsonify({"error": "Invalid date format. Use YYYY-MM-DD"}), 400
    summary = daily_summary(day)
    statuses = {**STATUSES_CONFIG, **get_statuses()}
    rows = (db.session.query(Student.college_id, Student.rank, Student.name, Student.group_name, Student.country,
                             Attendance.status)
            .join(Attendance, Attendance.student_id == Student.id)
            .filter(Attendance.date == day, Attendance.status != "present", Student.college_id.isnot(None))
            .order_by(Student.college_id, Student.group_name, Student.name).all())
    infractions = {}
    for college_id, rank, name, group_name, country, status in rows:
        info = statuses.get(status, {})
        infractions.setdefault(college_id, []).append({
            "rank": rank, "name": name, "group_name": group_name,
            "foreign": is_foreign_country(country),
            "status": info.get("ar", status), "weight": float(info.get("weight", 0) or 0),
        })
    for college in summary["colleges"]:
        college["infraction_list"] = infractions.get(college["id"], [])
    summary["settings"] = load_report_settings()
    return jsonify(summary)


# --- Backups (status + run now) ------------------------------------------------
@bp.route("/api/academy/backup", methods=["GET", "POST"])
@login_required
@academy_admin_required
@csrf_protect
def backup_api():
    import backup
    from flask import current_app
    from main import database_file
    instance_path = current_app.config["INSTANCE_PATH"]
    if request.method == "POST":
        db_file = database_file(current_app)
        if db_file is None:
            return jsonify({"error": "No database file to back up"}), 400
        status = backup.run_backup(db_file, instance_path)
    else:
        status = backup.load_status(instance_path)
    config = backup.load_config(instance_path)
    return jsonify({"status": status, "backup_dir": config["backup_dir"], "keep_days": config["backup_keep_days"],
                    "config_file": backup.config_path(instance_path)})
