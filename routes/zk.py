"""ZKTime 5.0 link: read punches from att2000.mdb and fill late arrivals.

Each college has its own ZKTime database path and timetable (Settings key below).
Students are linked to ZKTime by their attendance number (Student.zk_badge). The sync
only writes "late" records marked source="zk" and only ever changes or removes its own
records: any record without that mark (entered by hand or imported) is kept as it is.
"""
import json
import re
from datetime import date, datetime

from flask import Blueprint, jsonify, request
from flask_login import current_user, login_required

import zk_sync
from config import college_admin_required
from csrf import csrf_protect
from models import db, Attendance, AuditLog, Settings, Student, utcnow
from routes.api import college_attendance, college_students, json_body

bp = Blueprint("zk", __name__)

DEFAULT_CONFIG = {"mdb_path": "", "start_time": "08:00", "grace_minutes": 15,
                  "checkin_cutoff": "12:00", "last_sync": None}
MAX_SYNC_DAYS = 370
BADGE_RE = re.compile(r"^[0-9A-Za-z]{1,20}$")


def _config_key():
    return f"zk_sync:{current_user.college_id}"


def load_config():
    row = Settings.query.filter_by(key=_config_key()).first()
    config = dict(DEFAULT_CONFIG)
    if row:
        try:
            config.update(json.loads(row.value))
        except json.JSONDecodeError:
            pass
    return config


def save_config(config):
    row = Settings.query.filter_by(key=_config_key()).first()
    if row is None:
        row = Settings(key=_config_key(), value="")
        db.session.add(row)
    row.value = json.dumps(config, ensure_ascii=False)


def _require_mdb(config):
    if not config["mdb_path"]:
        raise zk_sync.ZKReadError("حدد أولًا مسار قاعدة بيانات ZKTime (att2000.mdb) في إعدادات الربط")


def _error(e, status=400):
    return jsonify({"error": str(e)}), status


@bp.route("/api/zk/config", methods=["GET", "PUT"])
@login_required
@college_admin_required
@csrf_protect
def config_api():
    config = load_config()
    if request.method == "GET":
        return jsonify(config)

    data = json_body()
    try:
        mdb_path = zk_sync.validate_mdb_path(data.get("mdb_path", config["mdb_path"]))
        start_time = str(data.get("start_time", config["start_time"])).strip()
        cutoff = str(data.get("checkin_cutoff", config["checkin_cutoff"])).strip()
        start, cutoff_time = zk_sync.parse_hhmm(start_time), zk_sync.parse_hhmm(cutoff)
    except zk_sync.ZKReadError as e:
        return _error(e)
    except ValueError:
        return _error("صيغة الوقت غير صحيحة (مثل 08:00)")
    grace = data.get("grace_minutes", config["grace_minutes"])
    if isinstance(grace, bool) or not isinstance(grace, int) or not 0 <= grace <= 240:
        return _error("دقائق السماح يجب أن تكون رقمًا صحيحًا بين 0 و240")
    if cutoff_time <= start:
        return _error("آخر وقت لبصمة الحضور يجب أن يكون بعد بداية الدوام")
    config.update({"mdb_path": mdb_path, "start_time": start.strftime("%H:%M"),
                   "grace_minutes": grace, "checkin_cutoff": cutoff_time.strftime("%H:%M")})
    save_config(config)
    db.session.commit()
    return jsonify(config)


@bp.route("/api/zk/mapping", methods=["GET", "PUT"])
@login_required
@college_admin_required
@csrf_protect
def mapping_api():
    if request.method == "PUT":
        return _save_mapping(json_body().get("mappings"))

    config = load_config()
    try:
        _require_mdb(config)
        today = date.today()
        zk = zk_sync.read_zktime(config["mdb_path"], today, today)
    except zk_sync.ZKReadError as e:
        return _error(e)

    students = college_students().order_by(Student.group_name, Student.id).all()
    by_badge = {s.zk_badge: s.id for s in students if s.zk_badge}
    suggestions = zk_sync.suggest_matches(
        zk["users"], [{"id": s.id, "name": s.name, "group_name": s.group_name} for s in students])
    linked_ids = set(by_badge.values())
    users = []
    for u in sorted(zk["users"], key=lambda u: (zk_sync.zk_group_number(u) or 99, u["badge"])):
        suggested = suggestions.get(u["badge"])
        # a suggestion pointing at a student already linked to another number is not offered
        if suggested and suggested[0] in linked_ids and by_badge.get(u["badge"]) != suggested[0]:
            suggested = None
        users.append({"badge": u["badge"], "name": u["name"], "dept": u["dept"],
                      "student_id": by_badge.get(u["badge"]),
                      "suggested_id": suggested[0] if suggested else None,
                      "method": suggested[1] if suggested else None})
    zk_badges = {u["badge"] for u in zk["users"]}
    return jsonify({
        "users": users,
        "students": [{"id": s.id, "rank": s.rank, "name": s.name, "group_name": s.group_name,
                      "zk_badge": s.zk_badge, "badge_missing": bool(s.zk_badge) and s.zk_badge not in zk_badges}
                     for s in students],
        "schedule": zk["schedules"][0] if zk["schedules"] else None,
    })


def _save_mapping(mappings):
    """mappings: {badge: student_id or null}. Each listed badge is (re)linked or unlinked."""
    if not isinstance(mappings, dict):
        return _error("mappings must be an object")
    students = {s.id: s for s in college_students().all()}
    chosen = {}
    for badge, student_id in mappings.items():
        if not BADGE_RE.match(str(badge)):
            return _error(f"رقم حضور غير صالح: {badge}")
        if student_id is None:
            continue
        if isinstance(student_id, bool) or not isinstance(student_id, int) or student_id not in students:
            return _error("Student not found", 404)
        if student_id in chosen.values():
            return _error(f"الدارس {students[student_id].name} مربوط بأكثر من رقم حضور")
        chosen[badge] = student_id
    for s in students.values():
        if s.zk_badge in mappings or s.id in chosen.values():
            s.zk_badge = None
    db.session.flush()
    for badge, student_id in chosen.items():
        students[student_id].zk_badge = badge
    db.session.commit()
    linked = sum(1 for s in students.values() if s.zk_badge)
    return jsonify({"message": f"تم حفظ الربط ({linked} دارسًا مربوطًا)", "linked": linked})


@bp.route("/api/zk/sync", methods=["POST"])
@login_required
@college_admin_required
@csrf_protect
def sync_api():
    """Preview (default) or apply filling late arrivals. Body: {start, end, apply}."""
    data = json_body()
    try:
        start = datetime.strptime(str(data.get("start")), "%Y-%m-%d").date()
        end = datetime.strptime(str(data.get("end")), "%Y-%m-%d").date()
    except ValueError:
        return _error("Invalid date format. Use YYYY-MM-DD")
    if start > end:
        return _error("Start date must be before end date")
    if (end - start).days >= MAX_SYNC_DAYS:
        return _error(f"الفترة طويلة جدًا (الحد الأقصى {MAX_SYNC_DAYS} يومًا)")

    config = load_config()
    try:
        _require_mdb(config)
        zk = zk_sync.read_zktime(config["mdb_path"], start, end)
    except zk_sync.ZKReadError as e:
        return _error(e)

    # Optional list of days to sync, so a day with an unusual schedule can be left out
    only_days = data.get("days")
    if only_days is not None:
        if not isinstance(only_days, list):
            return _error("days must be a list")
        try:
            only_days = {datetime.strptime(str(d), "%Y-%m-%d").date() for d in only_days}
        except ValueError:
            return _error("Invalid date format. Use YYYY-MM-DD")

    plan = plan_sync(zk["punches"], config, start, end, only_days)
    applied = data.get("apply") is True
    if applied:
        apply_sync(plan)
        config["last_sync"] = utcnow().isoformat(timespec="seconds")
        save_config(config)
        db.session.add(AuditLog(user_id=current_user.id, action="zk_sync", target_type="attendance",
                                new_value=json.dumps({"start": start.isoformat(), "end": end.isoformat(),
                                                      **plan["totals"]}, ensure_ascii=False)))
        db.session.commit()
    return jsonify({"applied": applied, "days": plan["days"], "totals": plan["totals"],
                    "unlinked_badges": plan["unlinked_badges"], "settings": {
                        k: config[k] for k in ("start_time", "grace_minutes", "checkin_cutoff")}})


def plan_sync(punches, config, start, end, only_days=None):
    """Work out the late records to create, update and remove, day by day."""
    start_time = zk_sync.parse_hhmm(config["start_time"])
    cutoff = zk_sync.parse_hhmm(config["checkin_cutoff"])
    grace = config["grace_minutes"]
    students = college_students().filter(Student.zk_badge.isnot(None)).all()
    by_badge = {s.zk_badge: s for s in students}
    first = zk_sync.first_check_ins(punches, cutoff)
    existing = {(r.student_id, r.date): r for r in college_attendance().filter(
        Attendance.date >= start, Attendance.date <= end)}

    days, creates, updates, removes = [], [], [], []
    for day in zk_sync.working_days(punches):
        if not start <= day <= end or (only_days is not None and day not in only_days):
            continue
        summary = {"date": day.isoformat(), "late": [], "no_punch": [], "on_time": 0,
                   "kept_manual": [], "removed": 0}
        for s in students:
            check_in = first.get((s.zk_badge, day))
            record = existing.get((s.id, day))
            late = check_in is not None and zk_sync.is_late(check_in, start_time, grace)
            if record is not None and record.source != zk_sync.SOURCE_ZK:
                if late:  # the hand-entered status (medical, permission...) stays
                    summary["kept_manual"].append({"name": s.name, "group": s.group_name,
                                                   "time": check_in.strftime("%H:%M"), "status": record.status})
                continue
            if check_in is None:
                summary["no_punch"].append({"name": s.name, "group": s.group_name})
            if late:
                summary["late"].append({"name": s.name, "group": s.group_name, "time": check_in.strftime("%H:%M")})
                if record is None:
                    creates.append((s.id, day))
                elif record.status != zk_sync.LATE_STATUS:
                    updates.append(record)
            else:
                if check_in is not None:
                    summary["on_time"] += 1
                if record is not None:  # an earlier sync marked it late; no longer late
                    removes.append(record)
                    summary["removed"] += 1
        days.append(summary)

    punched = {badge for badge, _ in punches}
    totals = {"days": len(days), "late": sum(len(d["late"]) for d in days),
              "created": len(creates), "updated": len(updates), "removed": len(removes),
              "kept_manual": sum(len(d["kept_manual"]) for d in days),
              "no_punch": sum(len(d["no_punch"]) for d in days)}
    return {"days": days, "totals": totals, "creates": creates, "updates": updates, "removes": removes,
            "unlinked_badges": len(punched - set(by_badge))}


def apply_sync(plan):
    for student_id, day in plan["creates"]:
        db.session.add(Attendance(student_id=student_id, date=day, status=zk_sync.LATE_STATUS,
                                  source=zk_sync.SOURCE_ZK))
    for record in plan["updates"]:
        record.status = zk_sync.LATE_STATUS
    for record in plan["removes"]:
        db.session.delete(record)
