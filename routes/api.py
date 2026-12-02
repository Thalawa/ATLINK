"""API-only application routes."""
from flask import Blueprint, render_template, request, jsonify, send_file, redirect, url_for, abort, session
from datetime import datetime, date, timedelta
import json
import os
import re
from threading import Timer
import openpyxl
from openpyxl import Workbook
from openpyxl.styles import PatternFill, Font, Alignment
from io import BytesIO
from flask_login import login_required, current_user
from sqlalchemy import false, func
from sqlalchemy.orm import joinedload

from models import db, Student, Attendance, Settings, College
from config import college_admin_required, academy_admin_required, get_statuses, STATUSES_CONFIG, FOREIGN_COUNTRIES
from csrf import csrf_protect

bp = Blueprint("api", __name__)

ALLOWED_PHOTO_MIMES = ("image/png", "image/jpeg", "image/jpg", "image/gif", "image/webp")
MAX_PHOTO_BYTES = 2 * 1024 * 1024  # photos are stored in the DB and sent with every student list
PHOTO_TOO_LARGE_MSG = "حجم الصورة كبير جدًا (الحد الأقصى 2 ميجابايت)"
XLSX_ONLY_MSG = "صيغة الملف غير مدعومة: يرجى حفظ الملف من Excel بصيغة ‎.xlsx"


def is_xlsx(filename):
    return (filename or "").lower().endswith(".xlsx")
PHOTO_DATA_URI_RE = re.compile(r"^data:image/(png|jpeg|jpg|gif|webp);base64,[A-Za-z0-9+/=\s]+$")


HEX_COLOR_RE = re.compile(r"^#(?:[0-9a-fA-F]{3}|[0-9a-fA-F]{6})$")
MAX_STATUS_CODE_LEN = 20  # Attendance.status is String(20)


# --- College isolation -------------------------------------------------------
# Every student/attendance access goes through these helpers so a user only ever
# sees or changes data of their own college. The academy admin has no college; it
# may READ the college it chose to view (session key below). Writes stay blocked for
# the academy by the role checks (college_admin_required / is_college_admin).
VIEW_COLLEGE_KEY = "academy_view_college_id"


def scope_college_id():
    """College whose data the current user works on, or None for no data."""
    if current_user.college_id is not None:
        return current_user.college_id  # college accounts: always their own college
    if current_user.is_academy_admin():
        return session.get(VIEW_COLLEGE_KEY)
    return None


def college_students():
    """Query of the students of the college in scope."""
    college_id = scope_college_id()
    if college_id is None:
        return Student.query.filter(false())
    return Student.query.filter(Student.college_id == college_id)


def get_student_or_404(student_id):
    """The student with this id if it belongs to the user's college, else 404
    (other colleges' students look exactly like non-existent ones)."""
    student = college_students().filter(Student.id == student_id).first()
    if student is None:
        abort(404)
    return student


def college_attendance():
    """Query of attendance records of the current user's college students."""
    return Attendance.query.filter(Attendance.student_id.in_(college_students().with_entities(Student.id)))


def json_body():
    """Return the JSON object body, or {} if missing/invalid (avoids 415/500 on bad input)."""
    data = request.get_json(silent=True)
    return data if isinstance(data, dict) else {}


def valid_status_codes():
    """Status codes accepted for attendance: defaults merged with saved custom statuses (same as the UI)."""
    return set(STATUSES_CONFIG) | set(get_statuses())


def validate_statuses(statuses):
    """Return an error message for an invalid statuses mapping, or None if it is valid."""
    if not isinstance(statuses, dict) or not statuses:
        return "statuses must be a non-empty object"
    for code, info in statuses.items():
        if not isinstance(code, str) or not code.strip() or len(code) > MAX_STATUS_CODE_LEN:
            return f"Invalid status code: {code!r}"
        if not isinstance(info, dict):
            return f"Invalid status definition for {code}"
        if not isinstance(info.get("ar"), str) or not info["ar"].strip():
            return f"Status {code}: Arabic name is required"
        if not isinstance(info.get("color"), str) or not HEX_COLOR_RE.match(info["color"]):
            return f"Status {code}: color must be #RRGGBB"
        weight = info.get("weight")
        if isinstance(weight, bool) or not isinstance(weight, (int, float)) or weight < 0:
            return f"Status {code}: weight must be a non-negative number"
    return None


def parse_manual_deduction(value):
    """Return a non-negative float, or raise ValueError."""
    if isinstance(value, bool):
        raise ValueError
    result = float(value)
    if result < 0 or result != result:  # negative or NaN
        raise ValueError
    return result


def normalize_photo(value):
    """Return a validated photo data URI, None to clear it, or raise ValueError.

    Only embedded raster images are accepted: the value is rendered as <img src>,
    so URLs or other markup would be an XSS vector.
    """
    if value is None:
        return None
    value = str(value).strip()
    if not value:
        return None
    if not PHOTO_DATA_URI_RE.match(value):
        raise ValueError("صيغة الصورة غير مدعومة (PNG / JPEG / GIF / WEBP فقط)")
    encoded_len = len(re.sub(r"\s", "", value.split(",", 1)[1]))
    if encoded_len * 3 // 4 > MAX_PHOTO_BYTES:
        raise ValueError(PHOTO_TOO_LARGE_MSG)
    return value


def clean_arabic_text(text):
    """Normalize Arabic text for resilient comparison."""
    if not text:
        return ""
    text = str(text).strip()
    # Remove tashkeel (diacritics) & tatweel
    text = re.sub(r"[\u064B-\u0652\u0670ـ]", "", text)
    # Normalize Alef variants: أ, إ, آ, ٱ -> ا
    text = re.sub(r"[أإآٱ]", "ا", text)
    # Normalize Yeh variants: ى -> ي
    text = re.sub(r"ى", "ي", text)
    # Normalize Teh Marbuta: ة -> ه
    text = re.sub(r"ة", "ه", text)
    # Normalize common spelling variations
    text = re.sub(r"\bيحي\b", "يحيي", text)
    text = re.sub(r"\bابرهيم\b", "ابراهيم", text)
    text = re.sub(r"\bاسمعيل\b", "اسماعيل", text)
    # Normalize compound prefixes: عبد, ابو, ابن
    text = re.sub(r"\bعبد\s*", "عبد", text)
    text = re.sub(r"\bابو\s*", "ابو", text)
    text = re.sub(r"\bابن\s*", "ابن", text)
    # Normalize spaces
    return " ".join(text.split())


def compact_arabic_text(text):
    """Remove all spaces from cleaned Arabic text to resolve joined/separated words."""
    cleaned = clean_arabic_text(text)
    return re.sub(r"\s+", "", cleaned)


def find_best_matching_student(name, candidate_students, group_hint=None):
    """
    Find matching student from candidate_students list using multi-stage matching.
    candidate_students is a list of dicts with:
    {'student': db_student, 'raw_name': str, 'group_name': str, 'clean': str, 'compact': str, 'tokens': set}
    """
    if not name:
        return None, "empty_name"

    clean_target = clean_arabic_text(name)
    compact_target = compact_arabic_text(name)
    tokens_target = set(clean_target.split())

    # Stage 0: Exact raw name match (prioritize matching group if provided)
    if group_hint:
        for c in candidate_students:
            if c["raw_name"] == name.strip() and c["group_name"] == group_hint:
                return c["student"], "exact_raw_group"
    for c in candidate_students:
        if c["raw_name"] == name.strip():
            return c["student"], "exact_raw"

    # Stage 1: Exact cleaned match
    if group_hint:
        for c in candidate_students:
            if c["clean"] == clean_target and c["group_name"] == group_hint:
                return c["student"], "exact_clean_group"
    for c in candidate_students:
        if c["clean"] == clean_target:
            return c["student"], "exact_clean"

    # Stage 2: Compact match (handles missing/extra spaces in compound or joined names)
    if group_hint:
        for c in candidate_students:
            if c["compact"] == compact_target and c["group_name"] == group_hint:
                return c["student"], "compact_match_group"
    for c in candidate_students:
        if c["compact"] == compact_target:
            return c["student"], "compact_match"

    # Stage 3: Token overlap / subset match (e.g. 3+ common tokens or high overlap ratio)
    best_cand = None
    best_score = 0
    for c in candidate_students:
        db_tokens = c["tokens"]
        common = tokens_target.intersection(db_tokens)
        min_len = min(len(tokens_target), len(db_tokens))
        if len(common) >= 3 or (min_len <= 3 and len(common) >= min_len - 1 and len(common) >= 2):
            score = len(common) / max(len(tokens_target), len(db_tokens))
            if group_hint and c["group_name"] == group_hint:
                score += 0.05
            if score > best_score:
                best_score = score
                best_cand = c["student"]

    if best_cand and best_score >= 0.6:
        return best_cand, f"token_match_{best_score:.2f}"

    return None, "no_match"



@bp.route("/")
def index():
    return redirect(url_for("auth.login"))


@bp.route("/dashboard")
@login_required
def dashboard():
    academy_view = None
    if current_user.is_academy_admin():
        # the academy has its own page; it may only look at a college it chose, read only
        academy_view = db.session.get(College, session.get(VIEW_COLLEGE_KEY) or 0)
        if academy_view is None:
            return redirect(url_for("academy.index"))
    return render_template(
        "index.html",
        is_admin=current_user.is_college_admin(),
        academy_view=academy_view is not None,
        college=college_report_info(academy_view or current_user.college),
        foreign_countries=FOREIGN_COUNTRIES,
    )


@bp.route("/help")
@login_required
def help_page():
    """User guide. Opens on the part for the user's role; the server guide is academy-only."""
    if current_user.is_academy_admin():
        role = "academy"
    elif current_user.is_college_admin():
        role = "admin"
    else:
        role = "user"
    return render_template("help.html", role=role)


def college_report_info(college):
    """Header/signature used by the dashboard's reports (previously hard-coded for one college)."""
    if college is None:
        return {"id": None, "name": "", "headerLine1": "", "headerLine2": "", "reportTitle": "يومية تمام الدارسين",
                "signatureName": "", "signatureTitle": "", "isOriginal": False}
    first_college_id = db.session.query(func.min(College.id)).scalar()
    return {
        "id": college.id,
        "name": college.name,
        "headerLine1": college.header_line or "",
        "headerLine2": college.name,
        "reportTitle": college.report_title or "يومية تمام الدارسين",
        "signatureName": college.director_name or "",
        "signatureTitle": college.director_title or "",
        # report designs saved in the browser before colleges existed belong to the original college
        "isOriginal": college.id == first_college_id,
    }


@bp.route("/api/settings", methods=["GET", "POST"])
@login_required
@csrf_protect
def settings_api():
    if request.method == "POST":
        if not current_user.is_academy_admin():
            return jsonify({"error": "Academy admin access required"}), 403
        data = json_body()
        if "statuses" not in data:
            return jsonify({"error": "Missing statuses field"}), 400
        error = validate_statuses(data["statuses"])
        if error:
            return jsonify({"error": error}), 400
        settings = Settings.query.filter_by(key="statuses").first()
        if settings:
            settings.value = json.dumps(data["statuses"])
        else:
            settings = Settings(key="statuses", value=json.dumps(data["statuses"]))
            db.session.add(settings)
        db.session.commit()
        return jsonify({"message": "Settings updated successfully"})
    return jsonify(get_statuses())


@bp.route("/api/students", methods=["GET", "POST"])
@login_required
@csrf_protect
def students_api():
    if request.method == "POST":
        if not current_user.is_college_admin():
            return jsonify({"error": "College admin access required"}), 403
        data = json_body()
        required_fields = ["rank", "name", "country", "group_name"]
        if not all(field in data for field in required_fields):
            return jsonify({"error": "Missing required fields"}), 400
        values = {f: str(data[f] if data[f] is not None else "").strip() for f in required_fields}
        empty = [f for f in required_fields if not values[f]]
        if empty:
            return jsonify({"error": f"Required fields cannot be empty: {', '.join(empty)}"}), 400
        try:
            photo = normalize_photo(data.get("photo"))
        except ValueError as e:
            return jsonify({"error": str(e)}), 400
        student = Student(
            rank=values["rank"],
            name=values["name"],
            country=values["country"],
            group_name=values["group_name"],
            photo=photo,
            college_id=current_user.college_id,
        )
        db.session.add(student)
        db.session.commit()
        return jsonify({"id": student.id, "message": "Student added successfully"}), 201

    statuses_config = get_statuses()
    from sqlalchemy.orm import joinedload
    all_students = college_students().options(joinedload(Student.attendances)).all()
    results = []
    for student in all_students:
        total_deductions = student.manual_deduction or 0.0
        for attendance in student.attendances:
            status_info = statuses_config.get(attendance.status, {})
            total_deductions += status_info.get("weight", 0.0)
        
        bio_dict = {}
        if student.bio_data:
            try:
                bio_dict = json.loads(student.bio_data)
            except Exception:
                bio_dict = {}

        results.append({
            "id": student.id,
            "rank": student.rank,
            "name": student.name,
            "country": student.country,
            "group_name": student.group_name,
            "manual_deduction": student.manual_deduction,
            "total_deductions": round(total_deductions, 2),
            "total_score": max(0, round(100 - total_deductions, 2)),
            "bio_data": bio_dict,
            "photo": student.photo,
        })
    return jsonify(results)


@bp.route("/api/students/<int:id>", methods=["PUT", "POST"])
@login_required
@college_admin_required
@csrf_protect
def update_student(id):
    student = get_student_or_404(id)
    data = request.json or {}

    if "rank" in data:
        val = str(data["rank"]).strip()
        if not val:
            return jsonify({"error": "الرتبة مطلوبة"}), 400
        student.rank = val

    if "name" in data:
        val = str(data["name"]).strip()
        if not val:
            return jsonify({"error": "اسم الدارس مطلوب"}), 400
        student.name = val

    if "country" in data:
        val = str(data["country"]).strip()
        if not val:
            return jsonify({"error": "السلاح / الدولة مطلوبة"}), 400
        student.country = val

    if "group_name" in data:
        val = str(data["group_name"]).strip()
        if not val:
            return jsonify({"error": "الجماعة مطلوبة"}), 400
        student.group_name = val

    if "manual_deduction" in data:
        try:
            student.manual_deduction = parse_manual_deduction(data["manual_deduction"])
        except (ValueError, TypeError):
            return jsonify({"error": "قيمة الخصم الإضافي غير صالحة"}), 400

    if "bio_data" in data:
        bio_val = data["bio_data"]
        if isinstance(bio_val, dict):
            cleaned_bio = {str(k).strip(): str(v).strip() for k, v in bio_val.items() if str(k).strip()}
            student.bio_data = json.dumps(cleaned_bio, ensure_ascii=False)
        elif isinstance(bio_val, str):
            try:
                parsed = json.loads(bio_val)
                student.bio_data = json.dumps(parsed, ensure_ascii=False)
            except Exception:
                pass

    if "photo" in data:
        try:
            student.photo = normalize_photo(data["photo"])
        except ValueError as e:
            return jsonify({"error": str(e)}), 400

    try:
        db.session.commit()
        return jsonify({
            "message": f"تم تحديث بيانات الدارس ({student.name}) بنجاح",
            "student": {
                "id": student.id,
                "rank": student.rank,
                "name": student.name,
                "country": student.country,
                "group_name": student.group_name,
                "manual_deduction": student.manual_deduction,
                "bio_data": json.loads(student.bio_data) if student.bio_data else {},
                "photo": student.photo,
            }
        })
    except Exception as e:
        db.session.rollback()
        return jsonify({"error": f"فشل حفظ التعديلات: {str(e)}"}), 500


@bp.route("/api/students/<int:id>/photo", methods=["POST"])
@login_required
@college_admin_required
@csrf_protect
def upload_student_photo(id):
    student = get_student_or_404(id)
    if "file" in request.files:
        file = request.files["file"]
        if file and file.filename:
            import base64
            mime = (file.content_type or "").lower()
            if mime not in ALLOWED_PHOTO_MIMES:
                return jsonify({"error": "صيغة الصورة غير مدعومة (PNG / JPEG / GIF / WEBP فقط)"}), 400
            content = file.read()
            if len(content) > MAX_PHOTO_BYTES:
                return jsonify({"error": PHOTO_TOO_LARGE_MSG}), 400
            b64_str = base64.b64encode(content).decode("utf-8")
            student.photo = f"data:{mime};base64,{b64_str}"
        else:
            return jsonify({"error": "ملف الصورة غير صالح"}), 400
    elif request.is_json and "photo" in (request.get_json(silent=True) or {}):
        try:
            student.photo = normalize_photo(request.get_json()["photo"])
        except ValueError as e:
            return jsonify({"error": str(e)}), 400
    else:
        return jsonify({"error": "لم يتم إرسال صورة"}), 400

    try:
        db.session.commit()
        return jsonify({
            "message": f"تم تحديث صورة الدارس ({student.name}) بنجاح",
            "photo": student.photo
        })
    except Exception as e:
        db.session.rollback()
        return jsonify({"error": f"فشل حفظ الصورة: {str(e)}"}), 500


@bp.route("/api/students/<int:id>/photo", methods=["DELETE"])
@login_required
@college_admin_required
@csrf_protect
def delete_student_photo(id):
    student = get_student_or_404(id)
    student.photo = None
    try:
        db.session.commit()
        return jsonify({"message": f"تم حذف صورة الدارس ({student.name}) بنجاح"})
    except Exception as e:
        db.session.rollback()
        return jsonify({"error": f"فشل حذف الصورة: {str(e)}"}), 500


@bp.route("/api/students/<int:id>", methods=["DELETE"])
@login_required
@college_admin_required
@csrf_protect
def delete_student(id):
    student = get_student_or_404(id)
    name = student.name
    db.session.delete(student)
    db.session.commit()
    return jsonify({"message": f"تم حذف الدارس ({name}) وسجلات حضوره بنجاح"})


@bp.route("/api/students/bulk-delete", methods=["POST"])
@login_required
@college_admin_required
@csrf_protect
def bulk_delete_students():
    data = request.json or {}
    student_ids = data.get("student_ids", [])
    if not student_ids or not isinstance(student_ids, list):
        return jsonify({"error": "يرجى تحديد دارس واحد على الأقل للحذف"}), 400

    try:
        students = college_students().filter(Student.id.in_(student_ids)).all()
        count = len(students)
        for s in students:
            db.session.delete(s)
        db.session.commit()
        return jsonify({"message": f"تم حذف {count} دارس وسجلات حضورهم بنجاح", "deleted_count": count})
    except Exception as e:
        db.session.rollback()
        return jsonify({"error": f"فشل حذف الدارسين: {str(e)}"}), 500


@bp.route("/api/students/delete-group", methods=["POST"])
@login_required
@college_admin_required
@csrf_protect
def delete_student_group():
    data = request.json or {}
    group_name = data.get("group_name", "").strip()
    if not group_name:
        return jsonify({"error": "يرجى تحديد اسم المجموعة أو الجناح المراد حذفه"}), 400

    try:
        students = college_students().filter_by(group_name=group_name).all()
        count = len(students)
        if count == 0:
            return jsonify({"error": f"لم يتم العثور على دارسين في ({group_name})"}), 404

        for s in students:
            db.session.delete(s)
        db.session.commit()
        return jsonify({"message": f"تم حذف جميع دارسي ({group_name}) وعددهم {count} دارس بنجاح", "deleted_count": count})
    except Exception as e:
        db.session.rollback()
        return jsonify({"error": f"فشل حذف المجموعة: {str(e)}"}), 500


@bp.route("/api/students/clear-bio", methods=["POST"])
@login_required
@college_admin_required
@csrf_protect
def clear_student_bio():
    data = request.json or {}
    student_ids = data.get("student_ids", [])
    group_name = data.get("group_name", "").strip()

    try:
        if group_name:
            students = college_students().filter_by(group_name=group_name).all()
        elif student_ids:
            students = college_students().filter(Student.id.in_(student_ids)).all()
        else:
            return jsonify({"error": "يرجى تحديد الدارسين أو المجموعة لمسح بياناتهم الشاملة"}), 400

        count = len(students)
        for s in students:
            s.bio_data = None
        db.session.commit()
        return jsonify({"message": f"تم مسح البيانات الشاملة لعدد {count} دارس بنجاح", "cleared_count": count})
    except Exception as e:
        db.session.rollback()
        return jsonify({"error": f"فشل مسح البيانات الشاملة: {str(e)}"}), 500


@bp.route("/api/students/clear-all", methods=["POST"])
@login_required
@college_admin_required
@csrf_protect
def clear_all_students():
    try:
        college_attendance().delete(synchronize_session=False)
        college_students().delete(synchronize_session=False)
        db.session.commit()
        return jsonify({"message": "All students and attendance records have been deleted successfully"})
    except Exception as e:
        db.session.rollback()
        return jsonify({"error": f"Failed to clear students: {str(e)}"}), 500


@bp.route("/api/students/<int:id>/manual-deduction", methods=["PATCH"])
@login_required
@college_admin_required
@csrf_protect
def update_manual_deduction(id):
    student = get_student_or_404(id)
    data = json_body()
    if "manual_deduction" not in data:
        return jsonify({"error": "Missing manual_deduction field"}), 400
    try:
        student.manual_deduction = parse_manual_deduction(data["manual_deduction"])
    except (ValueError, TypeError):
        return jsonify({"error": "Invalid deduction value (must be a number >= 0)"}), 400
    db.session.commit()
    return jsonify({"message": "Manual deduction updated successfully"})


@bp.route("/api/attendance", methods=["GET", "POST"])
@login_required
@csrf_protect
def attendance_api():
    if request.method == "POST":
        if not current_user.is_college_admin():
            return jsonify({"error": "College admin access required"}), 403
        data = json_body()
        required_fields = ["student_id", "date", "status"]
        if not all(field in data for field in required_fields):
            return jsonify({"error": "Missing required fields"}), 400
        try:
            date_obj = datetime.strptime(str(data["date"]), "%Y-%m-%d").date()
        except ValueError:
            return jsonify({"error": "Invalid date format. Use YYYY-MM-DD"}), 400
        if data["status"] not in valid_status_codes():
            return jsonify({"error": f"Unknown status: {data['status']}"}), 400
        if isinstance(data["student_id"], bool) or not isinstance(data["student_id"], int) \
                or college_students().filter(Student.id == data["student_id"]).first() is None:
            return jsonify({"error": "Student not found"}), 404
        record = Attendance.query.filter_by(student_id=data["student_id"], date=date_obj).first()
        if record:
            record.status = data["status"]
            record.source = None  # a manual edit wins over the ZKTime sync from now on
        else:
            record = Attendance(student_id=data["student_id"], date=date_obj, status=data["status"])
            db.session.add(record)
        db.session.commit()
        return jsonify({"message": "Attendance recorded successfully"}), 201

    date_str = request.args.get("date")
    if date_str:
        try:
            date_obj = datetime.strptime(date_str, "%Y-%m-%d").date()
            records = college_attendance().filter_by(date=date_obj).all()
        except ValueError:
            return jsonify({"error": "Invalid date format. Use YYYY-MM-DD"}), 400
    else:
        records = college_attendance().all()
    return jsonify([
        {"id": r.id, "student_id": r.student_id, "date": r.date.isoformat(), "status": r.status}
        for r in records
    ])


@bp.route("/api/attendance/range")
@login_required
def attendance_range_api():
    try:
        start_date = datetime.strptime(request.args.get("start"), "%Y-%m-%d").date()
        end_date = datetime.strptime(request.args.get("end"), "%Y-%m-%d").date()
    except (ValueError, TypeError):
        return jsonify({"error": "Invalid date format. Use YYYY-MM-DD"}), 400
    if start_date > end_date:
        return jsonify({"error": "Start date must be before end date"}), 400
    records = college_attendance().filter(Attendance.date >= start_date, Attendance.date <= end_date).all()
    return jsonify([
        {"id": r.id, "student_id": r.student_id, "date": r.date.isoformat(), "status": r.status}
        for r in records
    ])


@bp.route("/api/import-excel", methods=["POST"])
@login_required
@college_admin_required
@csrf_protect
def import_excel_api():
    from openpyxl import load_workbook
    if "file" not in request.files:
        return jsonify({"error": "No file provided"}), 400
    file = request.files["file"]
    if file.filename == "":
        return jsonify({"error": "No file selected"}), 400
    if not is_xlsx(file.filename):
        return jsonify({"error": XLSX_ONLY_MSG}), 400
    # Date headers only carry day/month ("الاثنين\n20/7"); without an explicit year
    # strptime defaults to 1900 and the records disappear from every date range.
    year_str = (request.form.get("year") or "").strip()
    if year_str:
        if not year_str.isdigit() or not 2000 <= int(year_str) <= 2100:
            return jsonify({"error": "Invalid year"}), 400
        import_year = int(year_str)
    else:
        import_year = date.today().year
    try:
        file.seek(0)
        wb = load_workbook(file)
        sheet_name = request.form.get("sheet") if request.form else None
        ws = wb[sheet_name] if sheet_name and sheet_name in wb.sheetnames else wb.active
        students_added = 0
        attendance_added = 0
        attendance_updated = 0
        STATUS_MAP = {
            "حاضر": "present", "غائب": "absent", "عيادة": "medical",
            "عارضة": "excused", "تأخير": "late",
        }
        headers = None
        header_row_idx = 1
        for try_row in [1, 2, 3, 4, 5]:
            temp_headers = [cell.value for cell in ws[try_row]]
            if any(temp_headers):
                headers = temp_headers
                header_row_idx = try_row
                break
        if not headers:
            return jsonify({"error": "Could not find header row in Excel file"}), 400
        rank_col = name_col = country_col = group_col = None
        date_columns = []
        for idx, header in enumerate(headers):
            if header is None:
                continue
            header_str = str(header).strip()
            header_clean = header_str.replace("/", " ").replace("\\", " ").replace("-", " ")
            header_clean = " ".join(header_clean.split())
            if "رتبة" in header_clean or "Rank" in header_clean:
                rank_col = idx
            elif "اسم" in header_clean or "Name" in header_clean:
                name_col = idx
            elif "دولة" in header_clean or "سلاح" in header_clean or "Country" in header_clean:
                country_col = idx
            elif "جماعة" in header_clean or "Group" in header_clean:
                group_col = idx
            else:
                try:
                    if "\n" in header_str:
                        date_part = header_str.split("\n")[1].strip()
                        date_obj = datetime.strptime(f"{date_part}/{import_year}", "%d/%m/%Y").date()
                        date_columns.append((idx, date_obj))
                except (ValueError, IndexError):
                    pass
        if rank_col is None or name_col is None or group_col is None:
            if len(headers) >= 4:
                # "is None" checks: column 0 is a valid index ("or" would skip it)
                rank_col = 0 if rank_col is None else rank_col
                name_col = 1 if name_col is None else name_col
                country_col = 2 if country_col is None else country_col
                group_col = 3 if group_col is None else group_col
        if rank_col is None or name_col is None or group_col is None:
            return jsonify({"error": "Could not find required columns (Rank, Name, Group)."}), 400
        for row_idx in range(header_row_idx + 1, ws.max_row + 1):
            row_data = [cell.value for cell in ws[row_idx]]
            if not row_data or not row_data[name_col]:
                continue
            rank = str(row_data[rank_col] or "").strip()
            name = str(row_data[name_col] or "").strip()
            country = str(row_data[country_col] or "").strip() if country_col is not None and len(row_data) > country_col else ""
            group_name = str(row_data[group_col] or "").strip()
            if not name:
                continue
            student = college_students().filter_by(name=name, group_name=group_name).first()
            if not student:
                student = Student(rank=rank, name=name, country=country, group_name=group_name,
                                  college_id=current_user.college_id)
                db.session.add(student)
                db.session.flush()
                students_added += 1
            for col_idx, att_date in date_columns:
                if col_idx >= len(row_data):
                    continue
                cell_val = row_data[col_idx]
                if not cell_val:
                    continue
                status_key = str(cell_val).strip()
                if status_key in STATUS_MAP:
                    # Upsert: re-importing the same sheet must not violate unique (student_id, date)
                    existing = Attendance.query.filter_by(student_id=student.id, date=att_date).first()
                    if existing:
                        existing.source = None  # the sheet's status is manual, the ZKTime sync keeps it
                        if existing.status != STATUS_MAP[status_key]:
                            existing.status = STATUS_MAP[status_key]
                            attendance_updated += 1
                    else:
                        db.session.add(Attendance(student_id=student.id, date=att_date, status=STATUS_MAP[status_key]))
                        attendance_added += 1
        db.session.commit()
        return jsonify({
            "message": f"Successfully imported {students_added} students and {attendance_added} attendance records"
                       + (f" ({attendance_updated} updated)" if attendance_updated else ""),
            "students_added": students_added,
            "attendance_added": attendance_added,
            "attendance_updated": attendance_updated,
            "year": import_year,
        })
    except Exception as e:
        db.session.rollback()
        return jsonify({"error": f"Import failed: {str(e)}"}), 500


@bp.route("/api/students/import-bio", methods=["POST"])
@login_required
@college_admin_required
@csrf_protect
def import_student_bio():
    if "file" not in request.files:
        return jsonify({"error": "No file uploaded"}), 400
    file = request.files["file"]
    if file.filename == "":
        return jsonify({"error": "No file selected"}), 400
    if not is_xlsx(file.filename):
        return jsonify({"error": XLSX_ONLY_MSG}), 400

    try:
        wb = openpyxl.load_workbook(file)
        ws = wb.active
        headers = []
        header_row_idx = 1
        for try_row in [1, 2, 3, 4, 5]:
            temp_headers = [cell.value for cell in ws[try_row]]
            if any(temp_headers):
                headers = temp_headers
                header_row_idx = try_row
                break
        if not headers:
            return jsonify({"error": "Could not find headers in Excel file"}), 400

        # Detect primary identity columns with prioritized matching
        name_col = rank_col = country_col = group_col = None
        bio_columns_map = {}  # col_idx -> clean_header_name

        # Pass 1: exact / high confidence column matches
        for idx, header in enumerate(headers):
            if header is None:
                continue
            header_str = str(header).strip()
            header_clean = header_str.replace("/", " ").replace("\\", " ").replace("-", " ")
            header_clean = " ".join(header_clean.split())
            header_lower = header_clean.lower()
            
            if name_col is None and (header_clean in ["الاسم", "اسم الدارس", "اسم الطالب", "الاسم ثلاثي", "الاسم رباعي", "الاسم بالكامل"] or header_lower in ["name", "student name", "full name"]):
                name_col = idx
            elif rank_col is None and (header_clean in ["الرتبة", "رتبة"] or header_lower in ["rank"]):
                rank_col = idx
            elif country_col is None and (header_clean in ["السلاح", "دولة", "الدولة", "السلاح / الدولة", "الدولة / السلاح", "الجنسية"] or header_lower in ["country", "branch", "nationality"]):
                country_col = idx
            elif group_col is None and (header_clean in ["الجماعة", "جماعة", "الفصيلة", "الجناح"] or header_lower in ["group", "platoon", "wing"]):
                group_col = idx

        # Pass 2: substring matches for unassigned headers
        for idx, header in enumerate(headers):
            if header is None or idx in [name_col, rank_col, country_col, group_col]:
                continue
            header_str = str(header).strip()
            header_clean = header_str.replace("/", " ").replace("\\", " ").replace("-", " ")
            header_clean = " ".join(header_clean.split())
            header_lower = header_clean.lower()

            if name_col is None and ("اسم" in header_clean or "name" in header_lower) and "رتبة" not in header_clean:
                name_col = idx
            elif rank_col is None and ("رتبة" in header_clean or "rank" in header_lower):
                rank_col = idx
            elif country_col is None and ("سلاح" in header_clean or "دولة" in header_clean or "country" in header_lower):
                country_col = idx
            elif group_col is None and ("جماعة" in header_clean or "group" in header_lower):
                group_col = idx
            else:
                bio_columns_map[idx] = header_str

        if name_col is None:
            name_col = 1 if len(headers) > 1 else 0

        # Build in-memory candidate list of all existing students for fast, accurate matching
        all_existing_students = college_students().all()
        candidate_students = []
        for s in all_existing_students:
            c_name = clean_arabic_text(s.name)
            candidate_students.append({
                "student": s,
                "raw_name": s.name.strip(),
                "group_name": s.group_name or "",
                "clean": c_name,
                "compact": compact_arabic_text(s.name),
                "tokens": set(c_name.split())
            })

        students_added = 0
        students_updated = 0

        for row_idx in range(header_row_idx + 1, ws.max_row + 1):
            row_data = [cell.value for cell in ws[row_idx]]
            if not row_data or len(row_data) <= name_col or not row_data[name_col]:
                continue
            
            name = str(row_data[name_col]).strip()
            if not name:
                continue

            rank = str(row_data[rank_col] or "").strip() if rank_col is not None and len(row_data) > rank_col else ""
            country = str(row_data[country_col] or "").strip() if country_col is not None and len(row_data) > country_col else ""
            group_name = str(row_data[group_col] or "").strip() if group_col is not None and len(row_data) > group_col else ""

            # Extract bio columns
            row_bio = {}
            for col_idx, col_name in bio_columns_map.items():
                if col_idx < len(row_data):
                    val = row_data[col_idx]
                    if val is not None and str(val).strip() != "":
                        if isinstance(val, (datetime, date)):
                            row_bio[col_name] = val.strftime("%Y-%m-%d")
                        else:
                            row_bio[col_name] = str(val).strip()

            # Find matching student using intelligent Arabic normalizer and token matching
            student, match_type = find_best_matching_student(name, candidate_students, group_hint=group_name)

            if student:
                existing_bio = json.loads(student.bio_data) if student.bio_data else {}
                existing_bio.update(row_bio)
                student.bio_data = json.dumps(existing_bio, ensure_ascii=False)
                if rank and (not student.rank or student.rank == "دارس"):
                    student.rank = rank
                if country and (not student.country or student.country == "-"):
                    student.country = country
                if group_name and not student.group_name:
                    student.group_name = group_name
                students_updated += 1
            else:
                student = Student(
                    rank=rank or "دارس",
                    name=name,
                    country=country or "-",
                    group_name=group_name or "الأولى",
                    bio_data=json.dumps(row_bio, ensure_ascii=False) if row_bio else None,
                    college_id=current_user.college_id,
                )
                db.session.add(student)
                c_name = clean_arabic_text(student.name)
                candidate_students.append({
                    "student": student,
                    "raw_name": student.name.strip(),
                    "group_name": student.group_name or "",
                    "clean": c_name,
                    "compact": compact_arabic_text(student.name),
                    "tokens": set(c_name.split())
                })
                students_added += 1

        db.session.commit()
        return jsonify({
            "message": f"تم بنجاح دمج وتحديث بيانات {students_updated} دارس" + (f" وإضافة {students_added} دارس جديد" if students_added > 0 else ""),
            "students_updated": students_updated,
            "students_added": students_added,
            "bio_columns": list(bio_columns_map.values())
        })
    except Exception as e:
        db.session.rollback()
        return jsonify({"error": f"فشل استيراد البيانات الشاملة: {str(e)}"}), 500


@bp.route("/api/students/merge-duplicates", methods=["POST"])
@login_required
@college_admin_required
@csrf_protect
def merge_duplicate_students():
    """Preview (default) or apply merging of students whose normalized names match.

    Body: {"apply": true} to write; anything else only returns the plan.
    """
    data = json_body()
    plan = plan_duplicate_merges(college_students())
    if data.get("apply") is not True:
        return jsonify({**plan, "applied": False})
    try:
        removed = apply_duplicate_merges(plan["merges"])
        db.session.commit()
    except Exception as e:
        db.session.rollback()
        return jsonify({"error": f"فشل دمج السجلات المكررة: {str(e)}"}), 500
    return jsonify({
        **plan,
        "applied": True,
        "message": f"تم دمج {len(plan['merges'])} مجموعة مكررة وحذف {removed} سجل مكرر بنجاح",
        "merged_groups": len(plan["merges"]),
        "removed_students": removed,
    })


# Placeholder values written by imports when a column is missing; a real value elsewhere wins.
DEFAULT_FIELD_VALUES = {"rank": {"", "دارس"}, "country": {"", "-"}, "group_name": {""}}


def _student_summary(s):
    return {"id": s.id, "rank": s.rank, "name": s.name, "country": s.country,
            "group_name": s.group_name, "attendance_count": len(s.attendances),
            "has_bio": bool(s.bio_data and json.loads(s.bio_data))}


def plan_duplicate_merges(students_query):
    """Group students by normalized name and decide which record to keep.

    The kept record is the one holding attendance (it carries the real group);
    otherwise the oldest. Sets that look like two different people are skipped:
    more than one record with attendance, bio data, or a manual deduction.
    """
    by_key = {}
    for s in students_query.order_by(Student.id).all():
        by_key.setdefault(compact_arabic_text(s.name), []).append(s)

    merges, skipped = [], []
    for records in by_key.values():
        if len(records) < 2:
            continue
        summaries = [_student_summary(s) for s in records]
        conflicts = []
        if sum(1 for s in records if s.attendances) > 1:
            conflicts.append("أكثر من سجل لديه سجلات حضور")
        if sum(1 for x in summaries if x["has_bio"]) > 1:
            conflicts.append("أكثر من سجل لديه بيانات شاملة")
        if sum(1 for s in records if s.manual_deduction) > 1:
            conflicts.append("أكثر من سجل لديه خصم يدوي")
        if conflicts:
            skipped.append({"students": summaries, "reasons": conflicts})
            continue
        keep = next((s for s in records if s.attendances), records[0])
        merges.append({"keep": _student_summary(keep),
                       "remove": [x for x in summaries if x["id"] != keep.id]})
    return {"merges": merges, "skipped": skipped}


def apply_duplicate_merges(merges):
    """Fold each 'remove' record into its 'keep' record and delete it. Returns removed count."""
    removed = 0
    for m in merges:
        keep = db.session.get(Student, m["keep"]["id"])
        keep_bio = json.loads(keep.bio_data) if keep.bio_data else {}
        for r in m["remove"]:
            dup = db.session.get(Student, r["id"])
            for k, v in (json.loads(dup.bio_data) if dup.bio_data else {}).items():
                if not keep_bio.get(k):
                    keep_bio[k] = v
            for field, defaults in DEFAULT_FIELD_VALUES.items():
                if (getattr(keep, field) or "") in defaults and (getattr(dup, field) or "") not in defaults:
                    setattr(keep, field, getattr(dup, field))
            if not keep.photo and dup.photo:
                keep.photo = dup.photo
            if not keep.zk_badge and dup.zk_badge:
                keep.zk_badge = dup.zk_badge
            if not keep.manual_deduction and dup.manual_deduction:
                keep.manual_deduction = dup.manual_deduction
            # Detach attendance from dup before deleting it: the delete-orphan cascade
            # would otherwise delete records still in dup.attendances.
            kept_dates = {a.date for a in keep.attendances}
            for att in list(dup.attendances):
                dup.attendances.remove(att)
                if att.date in kept_dates:
                    db.session.delete(att)
                else:
                    keep.attendances.append(att)
                    kept_dates.add(att.date)
            db.session.delete(dup)
            removed += 1
        keep.bio_data = json.dumps(keep_bio, ensure_ascii=False) if keep_bio else None
    return removed


@bp.route("/api/students/bio-columns", methods=["GET"])
@login_required
def get_bio_columns():
    students = college_students().filter(Student.bio_data.isnot(None)).all()
    all_keys = set()
    for s in students:
        if s.bio_data:
            try:
                data = json.loads(s.bio_data)
                all_keys.update(data.keys())
            except Exception:
                pass
    return jsonify(sorted(list(all_keys)))


@bp.route("/api/export", methods=["POST"])
@login_required
def export_excel():
    try:
        data = request.json
        start_date = datetime.strptime(data["start_date"], "%Y-%m-%d").date()
        end_date = datetime.strptime(data["end_date"], "%Y-%m-%d").date()
    except (KeyError, ValueError):
        return jsonify({"error": "Invalid request data. Requires start_date and end_date in YYYY-MM-DD format"}), 400
    if start_date > end_date:
        return jsonify({"error": "Start date must be before end date"}), 400
    statuses = get_statuses()
    dates = []
    current_date = start_date
    while current_date <= end_date:
        if current_date.weekday() not in [3, 4]:
            dates.append(current_date)
        current_date += timedelta(days=1)
    students = college_students().order_by(Student.group_name, Student.rank).all()
    records = college_attendance().filter(Attendance.date >= start_date, Attendance.date <= end_date).all()
    attendance_dict = {(r.student_id, r.date): r.status for r in records}
    wb = Workbook()
    ws = wb.active
    ws.title = "Attendance"
    ws.sheet_view.rightToLeft = True
    headers = [
        "الرتبة / Rank", "الأسم / Name", "الدولة / السلاح / Country", "الجماعة / Group",
    ]
    day_names = ["الاثنين", "الثلاثاء", "الأربعاء", "الخميس", "الجمعة", "السبت", "الأحد"]
    for date in dates:
        day_name = day_names[date.weekday()]
        headers.append(f"{day_name}\n{date.day}/{date.month}")
    headers.extend(["خصم الفترة\nPeriod Deductions", "خصم إضافي\nManual Deduction", "المجموع النهائي\nFinal Score (100)"])
    ws.append(headers)
    header_fill = PatternFill(start_color="1e40af", end_color="1e40af", fill_type="solid")
    header_font = Font(bold=True, color="ffffff", size=10)
    for cell in ws[1]:
        cell.fill = header_fill
        cell.font = header_font
        cell.alignment = Alignment(horizontal="center", vertical="center", wrap_text=True)
    status_fills = {k: PatternFill(start_color=v["color"].replace("#", ""), end_color=v["color"].replace("#", ""), fill_type="solid") for k, v in statuses.items()}
    ded_green_fill = PatternFill(start_color="16a34a", end_color="16a34a", fill_type="solid")
    ded_yellow_fill = PatternFill(start_color="facc15", end_color="facc15", fill_type="solid")
    ded_red_fill = PatternFill(start_color="dc2626", end_color="dc2626", fill_type="solid")

    for student in students:
        row = [student.rank, student.name, student.country, student.group_name]
        lifetime_deductions = student.manual_deduction or 0.0
        for attendance in student.attendances:
            status_info = statuses.get(attendance.status, {})
            lifetime_deductions += status_info.get("weight", 0.0)
        period_deductions = 0.0
        for current_date in dates:
            status = attendance_dict.get((student.id, current_date), "present")
            weight = statuses.get(status, {}).get("weight", 0.0)
            period_deductions += weight
            row.append(statuses.get(status, {}).get("ar", status))
        row.extend([f"{period_deductions:g}", f"{student.manual_deduction or 0:g}", f"{max(0, 100 - lifetime_deductions):g}"])
        ws.append(row)
        current_row = ws.max_row
        for col_idx, current_date in enumerate(dates, 5):
            status = attendance_dict.get((student.id, current_date), "present")
            cell = ws.cell(row=current_row, column=col_idx)
            cell.fill = status_fills.get(status, status_fills.get("present"))
            cell.font = Font(color="ffffff", size=9)
            cell.alignment = Alignment(horizontal="center", vertical="center")
        
        # Apply 8% (green), 12% (yellow), 16% (red) threshold colors to period deduction cell in Excel
        period_ded_cell = ws.cell(row=current_row, column=len(dates) + 5)
        period_ded_cell.alignment = Alignment(horizontal="center", vertical="center")
        if period_deductions >= 16:
            period_ded_cell.fill = ded_red_fill
            period_ded_cell.font = Font(color="ffffff", bold=True)
        elif period_deductions >= 12:
            period_ded_cell.fill = ded_yellow_fill
            period_ded_cell.font = Font(color="000000", bold=True)
        elif period_deductions >= 8:
            period_ded_cell.fill = ded_green_fill
            period_ded_cell.font = Font(color="ffffff", bold=True)
    ws.column_dimensions["A"].width = 20
    ws.column_dimensions["B"].width = 30
    ws.column_dimensions["C"].width = 20
    ws.column_dimensions["D"].width = 15
    output = BytesIO()
    wb.save(output)
    output.seek(0)
    return send_file(
        output,
        mimetype="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
        as_attachment=True,
        download_name=f"attendance_{start_date.strftime('%Y%m%d')}_{end_date.strftime('%Y%m%d')}.xlsx",
    )


# Bio-data keys holding the student's ID for the violations file, in order of preference:
# the national ID, else the passport number (foreign students have no national ID).
VIOLATION_ID_KEYS = ("الرقم القومي", "الرقم القومى", "رقم جواز السفر", "رقم الجواز", "جواز السفر")


def student_official_id(student):
    try:
        bio = json.loads(student.bio_data) if student.bio_data else {}
    except ValueError:
        bio = {}
    for key in VIOLATION_ID_KEYS:
        value = str(bio.get(key) or "").strip()
        if value:
            return value
    return ""


@bp.route("/api/export/violations", methods=["POST"])
@login_required
def export_violations():
    """One row per day a student has a status with a deduction (the "العقوبات" sheet).

    "التكرار" is the occurrence number of that violation for that student within the
    period (1, 2, 3...). Students with neither a national ID nor a passport number keep
    their rows with an empty, highlighted ID cell.
    """
    try:
        data = request.json
        start_date = datetime.strptime(data["start_date"], "%Y-%m-%d").date()
        end_date = datetime.strptime(data["end_date"], "%Y-%m-%d").date()
    except (KeyError, ValueError, TypeError):
        return jsonify({"error": "Invalid request data. Requires start_date and end_date in YYYY-MM-DD format"}), 400
    if start_date > end_date:
        return jsonify({"error": "Start date must be before end date"}), 400
    statuses = get_statuses()
    violation_codes = [k for k, v in statuses.items() if (v.get("weight") or 0) > 0]
    rows = (college_attendance()
            .join(Student, Attendance.student_id == Student.id)
            .filter(Attendance.date >= start_date, Attendance.date <= end_date,
                    Attendance.status.in_(violation_codes))
            .with_entities(Attendance, Student)
            .order_by(Student.group_name, Student.name, Student.id, Attendance.date)
            .all())

    wb = Workbook()
    ws = wb.active
    ws.title = "العقوبات"
    ws.sheet_view.rightToLeft = True
    ws.append(["الرقم القومي", "الاسم", "التاريخ", "المخالفة", "التكرار"])
    for cell in ws[1]:
        cell.fill = PatternFill(start_color="1f2937", end_color="1f2937", fill_type="solid")
        cell.font = Font(bold=True, color="ffffff")
        cell.alignment = Alignment(horizontal="center", vertical="center")
    no_id_fill = PatternFill(start_color="fde68a", end_color="fde68a", fill_type="solid")

    occurrences = {}   # (student id, status) -> times seen so far in the period
    missing_ids = 0
    for attendance, student in rows:
        key = (student.id, attendance.status)
        occurrences[key] = occurrences.get(key, 0) + 1
        official_id = student_official_id(student)
        ws.append([official_id, student.name, attendance.date,
                   statuses.get(attendance.status, {}).get("ar", attendance.status), occurrences[key]])
        id_cell = ws.cell(row=ws.max_row, column=1)
        id_cell.number_format = "@"   # keep all 14 digits
        ws.cell(row=ws.max_row, column=3).number_format = "m/d/yyyy"
        ws.cell(row=ws.max_row, column=5).alignment = Alignment(horizontal="center")
        if not official_id:
            id_cell.fill = no_id_fill
            missing_ids += 1
    for col, width in zip("ABCDE", (20, 34, 12, 22, 10)):
        ws.column_dimensions[col].width = width

    output = BytesIO()
    wb.save(output)
    output.seek(0)
    res = send_file(
        output,
        mimetype="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
        as_attachment=True,
        download_name=f"violations_{start_date.strftime('%Y%m%d')}_{end_date.strftime('%Y%m%d')}.xlsx",
    )
    res.headers["X-Violations-Count"] = str(ws.max_row - 1)
    res.headers["X-Missing-Id-Count"] = str(missing_ids)
    return res

@bp.route("/api/shutdown", methods=["POST"])
@login_required
@academy_admin_required
@csrf_protect
def shutdown_api():
    """Shutdown the server for every college (academy admin only)."""
    print("Shutdown requested. Closing application...")
    Timer(0.5, lambda: os._exit(0)).start()
    return jsonify({"message": "Server shutting down..."})