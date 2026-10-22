"""Academy management (academy admin only): colleges, accounts, unified statuses.

The academy admin manages the academy-wide setup but never edits students or
attendance; college data stays with each college admin.
"""
from flask import Blueprint, render_template, redirect, url_for, jsonify, request
from flask_login import login_required, current_user
from sqlalchemy import func

from datetime import datetime, date

from models import db, College, Student, User, Attendance
from config import academy_admin_required, STATUSES_CONFIG, get_statuses, is_foreign_country
from csrf import csrf_protect
from routes.api import json_body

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
