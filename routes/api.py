"""API-only application routes."""
from flask import Blueprint, render_template, request, jsonify, send_file, redirect, url_for
from datetime import datetime, timedelta
import json
import os
from threading import Timer
from openpyxl import Workbook
from openpyxl.styles import PatternFill, Font, Alignment
from io import BytesIO
from flask_login import login_required, current_user

from models import db, Student, Attendance, Settings
from config import admin_required, get_statuses, STATUSES_CONFIG
from csrf import csrf_protect

bp = Blueprint("api", __name__)


@bp.route("/")
def index():
    return redirect(url_for("auth.login"))


@bp.route("/dashboard")
@login_required
def dashboard():
    is_admin = current_user.is_authenticated and current_user.is_admin()
    return render_template("index.html", is_admin=is_admin)


@bp.route("/register", methods=["GET", "POST"])
def register():
    return redirect(url_for("auth.register"))


@bp.route("/logout")
def logout():
    return redirect(url_for("auth.logout"))


@bp.route("/api/settings", methods=["GET", "POST"])
@login_required
@csrf_protect
def settings_api():
    if request.method == "POST":
        if not current_user.is_admin():
            return jsonify({"error": "Admin access required"}), 403
        data = request.json
        if "statuses" not in data:
            return jsonify({"error": "Missing statuses field"}), 400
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
        if not current_user.is_admin():
            return jsonify({"error": "Admin access required"}), 403
        data = request.json
        required_fields = ["rank", "name", "country", "group_name"]
        if not all(field in data for field in required_fields):
            return jsonify({"error": "Missing required fields"}), 400
        group_name = str(data["group_name"]).strip()
        if not group_name:
            return jsonify({"error": "Group name is required"}), 400
        student = Student(
            rank=data["rank"],
            name=data["name"],
            country=data["country"],
            group_name=group_name,
        )
        db.session.add(student)
        db.session.commit()
        return jsonify({"id": student.id, "message": "Student added successfully"}), 201

    statuses_config = get_statuses()
    from sqlalchemy.orm import joinedload
    all_students = Student.query.options(joinedload(Student.attendances)).all()
    results = []
    for student in all_students:
        total_deductions = student.manual_deduction or 0.0
        for attendance in student.attendances:
            status_info = statuses_config.get(attendance.status, {})
            total_deductions += status_info.get("weight", 0.0)
        results.append({
            "id": student.id,
            "rank": student.rank,
            "name": student.name,
            "country": student.country,
            "group_name": student.group_name,
            "manual_deduction": student.manual_deduction,
            "total_deductions": round(total_deductions, 2),
            "total_score": max(0, round(100 - total_deductions, 2)),
        })
    return jsonify(results)


@bp.route("/api/students/<int:id>", methods=["DELETE"])
@login_required
@admin_required
@csrf_protect
def delete_student(id):
    student = Student.query.get_or_404(id)
    db.session.delete(student)
    db.session.commit()
    return jsonify({"message": "Student deleted successfully"})


@bp.route("/api/students/clear-all", methods=["POST"])
@login_required
@admin_required
@csrf_protect
def clear_all_students():
    try:
        Attendance.query.delete()
        Student.query.delete()
        db.session.commit()
        return jsonify({"message": "All students and attendance records have been deleted successfully"})
    except Exception as e:
        db.session.rollback()
        return jsonify({"error": f"Failed to clear students: {str(e)}"}), 500


@bp.route("/api/students/<int:id>/manual-deduction", methods=["PATCH"])
@login_required
@admin_required
@csrf_protect
def update_manual_deduction(id):
    student = Student.query.get_or_404(id)
    data = request.json
    if "manual_deduction" not in data:
        return jsonify({"error": "Missing manual_deduction field"}), 400
    try:
        student.manual_deduction = float(data["manual_deduction"])
        db.session.commit()
        return jsonify({"message": "Manual deduction updated successfully"})
    except ValueError:
        return jsonify({"error": "Invalid deduction value"}), 400


@bp.route("/api/attendance", methods=["GET", "POST"])
@login_required
@csrf_protect
def attendance_api():
    if request.method == "POST":
        if not current_user.is_admin():
            return jsonify({"error": "Admin access required"}), 403
        data = request.json
        required_fields = ["student_id", "date", "status"]
        if not all(field in data for field in required_fields):
            return jsonify({"error": "Missing required fields"}), 400
        try:
            date_obj = datetime.strptime(data["date"], "%Y-%m-%d").date()
        except ValueError:
            return jsonify({"error": "Invalid date format. Use YYYY-MM-DD"}), 400
        record = Attendance.query.filter_by(student_id=data["student_id"], date=date_obj).first()
        if record:
            record.status = data["status"]
        else:
            record = Attendance(student_id=data["student_id"], date=date_obj, status=data["status"])
            db.session.add(record)
        db.session.commit()
        return jsonify({"message": "Attendance recorded successfully"}), 201

    date_str = request.args.get("date")
    if date_str:
        try:
            date_obj = datetime.strptime(date_str, "%Y-%m-%d").date()
            records = Attendance.query.filter_by(date=date_obj).all()
        except ValueError:
            return jsonify({"error": "Invalid date format. Use YYYY-MM-DD"}), 400
    else:
        records = Attendance.query.all()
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
    records = Attendance.query.filter(Attendance.date >= start_date, Attendance.date <= end_date).all()
    return jsonify([
        {"id": r.id, "student_id": r.student_id, "date": r.date.isoformat(), "status": r.status}
        for r in records
    ])


@bp.route("/api/import-excel", methods=["POST"])
@login_required
@admin_required
@csrf_protect
def import_excel_api():
    from openpyxl import load_workbook
    if "file" not in request.files:
        return jsonify({"error": "No file provided"}), 400
    file = request.files["file"]
    if file.filename == "":
        return jsonify({"error": "No file selected"}), 400
    try:
        file.seek(0)
        wb = load_workbook(file)
        sheet_name = request.form.get("sheet") if request.form else None
        ws = wb[sheet_name] if sheet_name and sheet_name in wb.sheetnames else wb.active
        students_added = 0
        attendance_added = 0
        STATUS_MAP = {
            "حاضر": "present", "غائب": "absent", "عيادة": "medical",
            "عارضة": "excused", "تأخير": "late",
        }
        headers = None
        for try_row in [1, 2, 3, 4, 5]:
            temp_headers = [cell.value for cell in ws[try_row]]
            if any(temp_headers):
                headers = temp_headers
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
                        date_part = header_str.split("\n")[1]
                        date_obj = datetime.strptime(date_part, "%d/%m")
                        date_columns.append((idx, date_obj))
                except (ValueError, IndexError):
                    pass
        if rank_col is None or name_col is None or group_col is None:
            if len(headers) >= 4:
                rank_col = rank_col or 0
                name_col = name_col or 1
                country_col = country_col or 2
                group_col = group_col or 3
        if rank_col is None or name_col is None or group_col is None:
            return jsonify({"error": "Could not find required columns (Rank, Name, Group)."}), 400
        for row_idx in range(2, ws.max_row + 1):
            row_data = [cell.value for cell in ws[row_idx]]
            if not row_data or not row_data[name_col]:
                continue
            rank = str(row_data[rank_col] or "").strip()
            name = str(row_data[name_col] or "").strip()
            country = str(row_data[country_col] or "").strip() if country_col is not None and len(row_data) > country_col else ""
            group_name = str(row_data[group_col] or "").strip()
            if not name:
                continue
            student = Student.query.filter_by(name=name, group_name=group_name).first()
            if not student:
                student = Student(rank=rank, name=name, country=country, group_name=group_name)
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
                    attendance = Attendance(student_id=student.id, date=att_date, status=STATUS_MAP[status_key])
                    db.session.add(attendance)
                    attendance_added += 1
        db.session.commit()
        return jsonify({"message": f"Successfully imported {students_added} students and {attendance_added} attendance records"})
    except Exception as e:
        db.session.rollback()
        return jsonify({"error": f"Import failed: {str(e)}"}), 500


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
    students = Student.query.order_by(Student.group_name, Student.rank).all()
    records = Attendance.query.filter(Attendance.date >= start_date, Attendance.date <= end_date).all()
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

@bp.route("/api/shutdown", methods=["POST"])
@login_required
@admin_required
@csrf_protect
def shutdown_api():
    """Shutdown the Flask server and exit the process (admin only)."""
    print("Shutdown requested. Closing application...")
    Timer(0.5, lambda: os._exit(0)).start()
    return jsonify({"message": "Server shutting down..."})