from flask import Flask, render_template, request, jsonify, send_file, redirect, url_for
from flask_sqlalchemy import SQLAlchemy
from flask_login import LoginManager, UserMixin, login_user, logout_user, login_required, current_user
from werkzeug.security import generate_password_hash, check_password_hash
from datetime import datetime, timedelta, date
import json
import os
from openpyxl import Workbook, load_workbook
from openpyxl.styles import PatternFill, Font, Alignment, Border, Side
from io import BytesIO
from typing import Dict, List, Tuple
from threading import Timer
import sys
from functools import wraps

# Helper functions for PyInstaller paths
def resource_path(relative_path):
    """ Get absolute path to resource, works for dev and for PyInstaller """
    try:
        base_path = sys._MEIPASS
    except Exception:
        base_path = os.path.dirname(os.path.abspath(__file__))
    return os.path.join(base_path, relative_path)

def get_instance_path():
    """ Get absolute path to instance folder next to exe or in dev """
    if getattr(sys, 'frozen', False):
        return os.path.join(os.path.dirname(sys.executable), 'instance')
    return os.path.join(os.path.dirname(os.path.abspath(__file__)), 'instance')

# Initialize Flask with specific folders for bundling
instance_path = get_instance_path()
if not os.path.exists(instance_path):
    os.makedirs(instance_path)

app = Flask(__name__, 
            template_folder=resource_path('templates'),
            static_folder=resource_path('static'))

app.config["SQLALCHEMY_DATABASE_URI"] = f"sqlite:///{os.path.join(instance_path, 'attendance.db')}"
app.config["SQLALCHEMY_TRACK_MODIFICATIONS"] = False
app.config["SECRET_KEY"] = os.environ.get("SECRET_KEY", "your-secret-key-change-this-in-production")

db = SQLAlchemy(app)
login_manager = LoginManager()
login_manager.init_app(app)
login_manager.login_view = "login"
login_manager.login_message = "Please log in to access this page."

# Attendance status configurations with display names, colors, and weights
STATUSES_CONFIG = {
    "present": {"ar": "حاضر", "en": "Present", "color": "#22c55e", "weight": 0.0},
    "absent": {"ar": "غائب", "en": "Absent", "color": "#ef4444", "weight": 4.0},
    "medical": {"ar": "عيادة", "en": "Medical", "color": "#3b82f6", "weight": 1.0},
    "excused": {"ar": "عارضة", "en": "Excused", "color": "#f59e0b", "weight": 2.0},
    "late": {"ar": "تأخير", "en": "Late", "color": "#8b5cf6", "weight": 0.5},
}


class User(UserMixin, db.Model):
    """Model for user authentication"""
    
    id = db.Column(db.Integer, primary_key=True)
    username = db.Column(db.String(80), unique=True, nullable=False)
    password_hash = db.Column(db.String(255), nullable=False)
    email = db.Column(db.String(120), unique=True, nullable=False)
    role = db.Column(db.String(20), default="user")  # "admin" or "user"
    created_at = db.Column(db.DateTime, default=datetime.utcnow)
    
    def set_password(self, password):
        """Hash and set password"""
        self.password_hash = generate_password_hash(password)
    
    def check_password(self, password):
        """Check if provided password matches hash"""
        return check_password_hash(self.password_hash, password)
    
    def is_admin(self):
        """Check if user is admin"""
        return self.role == "admin"


class Settings(db.Model):
    """Model for storing application settings"""

    id = db.Column(db.Integer, primary_key=True)
    key = db.Column(db.String(50), unique=True, nullable=False)
    value = db.Column(db.Text, nullable=False)


class Student(db.Model):
    """Model for student records"""

    id = db.Column(db.Integer, primary_key=True)
    rank = db.Column(db.String(50), nullable=False)
    name = db.Column(db.String(100), nullable=False)
    country = db.Column(db.String(50), nullable=False)
    group_name = db.Column(db.String(50), nullable=False)
    manual_deduction = db.Column(db.Float, default=0.0)
    created_at = db.Column(db.DateTime, default=datetime.utcnow)

    attendances = db.relationship(
        "Attendance", backref="student", lazy=True, cascade="all, delete-orphan"
    )


class Attendance(db.Model):
    """Model for attendance records"""

    id = db.Column(db.Integer, primary_key=True)
    student_id = db.Column(db.Integer, db.ForeignKey("student.id"), nullable=False)
    date = db.Column(db.Date, nullable=False)
    status = db.Column(db.String(20), nullable=False, default="present")

    __table_args__ = (
        db.UniqueConstraint("student_id", "date", name="unique_attendance"),
    )


@login_manager.user_loader
def load_user(user_id):
    """Load user by ID for Flask-Login"""
    return User.query.get(int(user_id))


def admin_required(f):
    """Decorator to require admin role"""
    @wraps(f)
    def decorated_function(*args, **kwargs):
        if not current_user.is_authenticated or not current_user.is_admin():
            return jsonify({"error": "Admin access required"}), 403
        return f(*args, **kwargs)
    return decorated_function


def get_statuses() -> Dict:
    """Retrieve current status configuration from database or return defaults"""
    settings = Settings.query.filter_by(key="statuses").first()
    if settings:
        try:
            return json.loads(settings.value)
        except json.JSONDecodeError:
            return STATUSES_CONFIG
    return STATUSES_CONFIG


def init_db():
    """Initialize database with default settings if they don't exist"""
    with app.app_context():
        # Create tables if they do not exist (do not drop them)
        db.create_all()
        
        # Add default statuses if they don't exist
        if not Settings.query.filter_by(key="statuses").first():
            settings = Settings(key="statuses", value=json.dumps(STATUSES_CONFIG))
            db.session.add(settings)
            db.session.commit()
        
        # Create default admin user if not exists
        if not User.query.filter_by(username="admin").first():
            admin = User()
            admin.username = "admin"
            admin.email = "admin@attendance.local"
            admin.set_password("admin")  # Change this password!
            admin.role = "admin"
            db.session.add(admin)
            db.session.commit()
            print("[OK] Database initialized successfully!")
            print("Default admin user created. Username: admin, Password: admin")
            print("[WARNING] CHANGE THE DEFAULT PASSWORD IMMEDIATELY!")


init_db()


# Authentication Routes
@app.route("/login", methods=["GET", "POST"])
def login():
    """Handle user login"""
    if request.method == "POST":
        data = request.form if request.form else request.json
        username = data.get("username")
        password = data.get("password")
        
        if not username or not password:
            error = "Username and password required"
            if request.json:
                return jsonify({"error": error}), 400
            return render_template("login.html", error=error)
        
        user = User.query.filter_by(username=username).first()
        
        if user and user.check_password(password):
            login_user(user)
            next_page = request.args.get("next")
            return redirect(next_page) if next_page else redirect(url_for("dashboard"))
        else:
            error = "Invalid username or password"
            if request.json:
                return jsonify({"error": error}), 401
            return render_template("login.html", error=error)
    
    return render_template("login.html")


@app.route("/register", methods=["GET", "POST"])
def register():
    """Handle user registration - allows all users including admins to create new accounts"""
    if request.method == "POST":
        if request.is_json:
            data = request.get_json()
        else:
            data = request.form.to_dict()
        
        username = data.get("username")
        email = data.get("email")
        password = data.get("password")
        password_confirm = data.get("password_confirm")
        
        if not all([username, email, password, password_confirm]):
            error = "All fields are required"
            if request.is_json:
                return jsonify({"error": error}), 400
            return render_template("register.html", error=error)
        
        if len(password) < 6:
            error = "Password must be at least 6 characters"
            if request.is_json:
                return jsonify({"error": error}), 400
            return render_template("register.html", error=error)
        
        if password != password_confirm:
            error = "Passwords do not match"
            if request.is_json:
                return jsonify({"error": error}), 400
            return render_template("register.html", error=error)
        
        if User.query.filter_by(username=username).first():
            error = "Username already exists"
            if request.is_json:
                return jsonify({"error": error}), 400
            return render_template("register.html", error=error)
        
        if User.query.filter_by(email=email).first():
            error = "Email already exists"
            if request.is_json:
                return jsonify({"error": error}), 400
            return render_template("register.html", error=error)
        
        try:
            user = User()
            user.username = username
            user.email = email
            user.set_password(password)
            user.role = "user"
            db.session.add(user)
            db.session.commit()
            
            message = "Account created successfully! Please log in."
            if request.is_json:
                return jsonify({"message": message}), 201
            return render_template("register.html", success=message)
        except Exception as e:
            db.session.rollback()
            error = f"Registration failed: {str(e)}"
            if request.is_json:
                return jsonify({"error": error}), 500
            return render_template("register.html", error=error)
    
    return render_template("register.html")


@app.route("/logout")
@login_required
def logout():
    """Handle user logout"""
    logout_user()
    return redirect(url_for("login"))


@app.route("/api/change-password", methods=["POST"])
@login_required
def change_password():
    """Change current logged in user password verifying recent password"""
    if request.is_json:
        data = request.get_json()
    else:
        data = request.form.to_dict()
    
    current_password = data.get("current_password")
    new_password = data.get("new_password")
    confirm_password = data.get("confirm_password")
    
    if not all([current_password, new_password, confirm_password]):
        return jsonify({"error": "جميع الحقول مطلوبة"}), 400
    
    if not current_user.check_password(current_password):
        return jsonify({"error": "كلمة المرور الحالية غير صحيحة"}), 400
    
    if len(new_password) < 6:
        return jsonify({"error": "كلمة المرور الجديدة يجب أن تكون 6 أحرف على الأقل"}), 400
    
    if new_password != confirm_password:
        return jsonify({"error": "كلمات المرور الجديدة غير متطابقة"}), 400
    
    try:
        current_user.set_password(new_password)
        db.session.commit()
        return jsonify({"message": "تم تغيير كلمة المرور بنجاح"}), 200
    except Exception as e:
        db.session.rollback()
        return jsonify({"error": f"فشل تغيير كلمة المرور: {str(e)}"}), 500



@app.route("/")
def index():
    """Always redirect to login page"""
    return redirect(url_for("login"))


@app.route("/dashboard")
@login_required
def dashboard():
    """Render main application page (authenticated users only)"""
    return render_template("index.html", is_admin=current_user.is_admin())


@app.route("/api/settings", methods=["GET", "POST"])
@login_required
def settings():
    """GET: Return current status configurations
    POST: Update status configurations (admin only)
    """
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


@app.route("/api/students", methods=["GET", "POST"])
@login_required
def students():
    """GET: List all students (all users)
    POST: Add a new student (admin only)
    """
    if request.method == "POST":
        # Only admins can add students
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

    # Fetch statistics for each student (all users can view)
    statuses_config = get_statuses()
    all_students = Student.query.all()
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
            "total_score": max(0, round(100 - total_deductions, 2))
        })
        
    return jsonify(results)


@app.route("/api/students/<int:id>", methods=["DELETE"])
@login_required
@admin_required
def delete_student(id):
    """Delete a student by ID (admin only)"""
    student = Student.query.get_or_404(id)
    db.session.delete(student)
    db.session.commit()
    return jsonify({"message": "Student deleted successfully"})


@app.route("/api/students/clear-all", methods=["POST"])
@login_required
@admin_required
def clear_all_students():
    """Delete all students and their attendance records (admin only)"""
    try:
        # Delete all attendance records first (due to foreign key constraint)
        Attendance.query.delete()
        # Delete all students
        Student.query.delete()
        db.session.commit()
        return jsonify({"message": "All students and attendance records have been deleted successfully"})
    except Exception as e:
        db.session.rollback()
        return jsonify({"error": f"Failed to clear students: {str(e)}"}), 500


@app.route("/api/students/<int:id>/manual-deduction", methods=["PATCH"])
@login_required
@admin_required
def update_manual_deduction(id):
    """Update manual deduction for a student (admin only)"""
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


@app.route("/api/attendance", methods=["GET", "POST"])
@login_required
def attendance():
    """GET: Retrieve attendance records (all users)
    POST: Create or update an attendance record (admin only)
    """
    if request.method == "POST":
        # Only admins can modify attendance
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

        # Use first_or_create pattern
        record = Attendance.query.filter_by(
            student_id=data["student_id"], date=date_obj
        ).first()

        if record:
            record.status = data["status"]
        else:
            record = Attendance(
                student_id=data["student_id"], date=date_obj, status=data["status"]
            )
            db.session.add(record)

        db.session.commit()
        return jsonify({"message": "Attendance recorded successfully"}), 201

    # All users can read attendance
    date_str = request.args.get("date")
    if date_str:
        try:
            date_obj = datetime.strptime(date_str, "%Y-%m-%d").date()
            records = Attendance.query.filter_by(date=date_obj).all()
        except ValueError:
            return jsonify({"error": "Invalid date format. Use YYYY-MM-DD"}), 400
    else:
        records = Attendance.query.all()

    return jsonify(
        [
            {
                "id": record.id,
                "student_id": record.student_id,
                "date": record.date.isoformat(),
                "status": record.status,
            }
            for record in records
        ]
    )


@app.route("/api/attendance/range")
@login_required
def attendance_range():
    """Get attendance records within a date range (all users)"""
    try:
        start_date = datetime.strptime(request.args.get("start"), "%Y-%m-%d").date()
        end_date = datetime.strptime(request.args.get("end"), "%Y-%m-%d").date()
    except (ValueError, TypeError):
        return jsonify({"error": "Invalid date format. Use YYYY-MM-DD"}), 400

    if start_date > end_date:
        return jsonify({"error": "Start date must be before end date"}), 400

    records = Attendance.query.filter(
        Attendance.date >= start_date, Attendance.date <= end_date
    ).all()

    return jsonify(
        [
            {
                "id": record.id,
                "student_id": record.student_id,
                "date": record.date.isoformat(),
                "status": record.status,
            }
            for record in records
        ]
    )


@app.route("/api/import-excel", methods=["POST"])
@login_required
@admin_required
def import_excel():
    """Import student and attendance data from Excel file (admin only)"""
    if "file" not in request.files:
        return jsonify({"error": "No file provided"}), 400

    file = request.files["file"]
    if file.filename == "":
        return jsonify({"error": "No file selected"}), 400

    try:
        file.seek(0)  # Reset file pointer
        wb = load_workbook(file)
        
        # Get sheet name from form data, use active sheet if not specified
        sheet_name = request.form.get('sheet') if request.form else None
        if sheet_name and sheet_name in wb.sheetnames:
            ws = wb[sheet_name]
        else:
            ws = wb.active

        students_added = 0
        attendance_added = 0

        # Map Arabic status names to internal codes
        STATUS_MAP = {
            "حاضر": "present",
            "غائب": "absent",
            "عيادة": "medical",
            "عارضة": "excused",
            "تأخير": "late",
        }

        # Read header row to identify column positions
        # Try multiple rows for headers (some files have blank rows at top)
        headers = None
        header_row_idx = None
        for try_row in [1, 2, 3, 4, 5]:
            temp_headers = [cell.value for cell in ws[try_row]]
            if any(temp_headers):  # Found non-empty row
                headers = temp_headers
                header_row_idx = try_row
                break
        
        if not headers:
            return jsonify({"error": "Could not find header row in Excel file"}), 400
        
        # Find column indices by header name
        rank_col = None
        name_col = None
        country_col = None
        group_col = None
        date_columns = []
        
        for idx, header in enumerate(headers):
            if header is None:
                continue
            header_str = str(header).strip()
            # More flexible matching for Arabic headers - remove slashes and extra spaces
            header_clean = header_str.replace("/", " ").replace("\\", " ").replace("-", " ")
            # Normalize multiple spaces to single space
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
                # Try to parse as date header
                try:
                    if "\n" in header_str:
                        date_part = header_str.split("\n")[1]
                        date_obj = datetime.strptime(date_part, "%d/%m")
                        date_columns.append((idx, date_obj))
                except (ValueError, IndexError):
                    pass
        
        # Fallback: if headers not found by name, try positional mapping (common in exported files)
        if rank_col is None or name_col is None or group_col is None:
            # Try to use first 4 columns as fallback
            if len(headers) >= 4:
                if rank_col is None:
                    rank_col = 0
                if name_col is None:
                    name_col = 1
                if country_col is None:
                    country_col = 2
                if group_col is None:
                    group_col = 3
        
        # Validate required columns found
        if rank_col is None or name_col is None or group_col is None:
            found_headers = [str(h) for h in headers if h is not None]
            return jsonify({
                "error": f"Could not find required columns (Rank, Name, Group). Found headers: {', '.join(found_headers[:10])}. Please ensure your Excel file has columns for Rank, Name, and Group."
            }), 400

        # Batch operations for efficiency
        new_students = []
        new_attendances = []

        for row_idx in range(2, ws.max_row + 1):  # Start from row 2 (after header row)
            row_data = [cell.value for cell in ws[row_idx]]
            
            # Skip if row is empty or missing name
            if not row_data or not row_data[name_col]:
                continue
            
            # Extract student data
            rank = str(row_data[rank_col] or "").strip()
            name = str(row_data[name_col] or "").strip()
            country = str(row_data[country_col] or "").strip() if country_col is not None and len(row_data) > country_col else ""
            group_name = str(row_data[group_col] or "").strip()
            
            # Skip if no name
            if not name:
                continue
            
            # Check if student already exists (by name and group)
            student = Student.query.filter_by(
                name=name,
                group_name=group_name
            ).first()

            if not student:
                student = Student(
                    rank=rank,
                    name=name,
                    country=country,
                    group_name=group_name,
                )
                db.session.add(student)
                db.session.flush()  # Get student ID
                students_added += 1
            
            # Process attendance for each date column
            for col_idx, att_date in date_columns:
                if col_idx >= len(row_data):
                    continue
                    
                cell_val = row_data[col_idx]
                if not cell_val:
                    continue

                status_key = str(cell_val).strip()
                if status_key in STATUS_MAP:
                    attendance = Attendance(
                        student_id=student.id,
                        date=att_date,
                        status=STATUS_MAP[status_key],
                    )
                    new_attendances.append(attendance)
                    db.session.add(attendance)
                    attendance_added += 1

        # Commit all changes in one transaction
        db.session.commit()

        return jsonify(
            {
                "message": f"Successfully imported {students_added} students and {attendance_added} attendance records"
            }
        )

    except Exception as e:
        db.session.rollback()
        return jsonify({"error": f"Import failed: {str(e)}"}), 500


@app.route('/api/shutdown', methods=['POST'])
@login_required
@admin_required
def shutdown():
    """Shutdown the Flask server and exit the process (admin only)."""
    print("Shutdown requested. Closing application...")
    # Delay exit slightly to allow response to reach client
    Timer(0.5, lambda: os._exit(0)).start()
    return jsonify({"message": "Server shutting down..."})


@app.route("/api/export", methods=["POST"])
@login_required
def export_excel():
    """Export attendance data to Excel format (all users can export)"""
    try:
        data = request.json
        start_date = datetime.strptime(data["start_date"], "%Y-%m-%d").date()
        end_date = datetime.strptime(data["end_date"], "%Y-%m-%d").date()
    except (KeyError, ValueError):
        return jsonify(
            {
                "error": "Invalid request data. Requires start_date and end_date in YYYY-MM-DD format"
            }
        ), 400

    if start_date > end_date:
        return jsonify({"error": "Start date must be before end date"}), 400

    statuses = get_statuses()

    # Generate list of dates (excluding Thursdays and Fridays)
    dates = []
    current_date = start_date
    while current_date <= end_date:
        if current_date.weekday() not in [3, 4]:
            dates.append(current_date)
        current_date += timedelta(days=1)

    # Get all students sorted by group and rank
    students = Student.query.order_by(Student.group_name, Student.rank).all()

    # Prepare attendance data in a dictionary for fast lookup
    records = Attendance.query.filter(
        Attendance.date >= start_date, Attendance.date <= end_date
    ).all()

    attendance_dict = {}
    for record in records:
        key = (record.student_id, record.date)
        attendance_dict[key] = record.status

    # Create workbook
    wb = Workbook()
    ws = wb.active
    ws.title = "Attendance"
    ws.sheet_view.rightToLeft = True

    # Headers
    headers = [
        "الرتبة / Rank",
        "الأسم / Name",
        "الدولة / السلاح / Country",
        "الجماعة / Group",
    ]
    day_names = [
        "الاثنين",
        "الثلاثاء",
        "الأربعاء",
        "الخميس",
        "الجمعة",
        "السبت",
        "الأحد",
    ]

    for date in dates:
        day_name = day_names[date.weekday()]
        headers.append(f"{day_name}\n{date.day}/{date.month}")

    headers.append("خصم الفترة\nPeriod Deductions")
    headers.append("خصم إضافي\nManual Deduction")
    headers.append("المجموع النهائي\nFinal Score (100)")

    ws.append(headers)

    # Format header row
    header_fill = PatternFill(
        start_color="1e40af", end_color="1e40af", fill_type="solid"
    )
    header_font = Font(bold=True, color="ffffff", size=10)

    for cell in ws[1]:
        cell.fill = header_fill
        cell.font = header_font
        cell.alignment = Alignment(
            horizontal="center", vertical="center", wrap_text=True
        )

    # Prepare status fills
    status_fills = {}
    for status_key, config in statuses.items():
        status_fills[status_key] = PatternFill(
            start_color=config["color"].replace("#", ""),
            end_color=config["color"].replace("#", ""),
            fill_type="solid",
        )

    # Add student rows
    for student in students:
        row = [student.rank, student.name, student.country, student.group_name]
        period_deductions = 0.0
        
        # Calculate total lifetime deductions for the final score
        lifetime_deductions = student.manual_deduction or 0.0
        for attendance in student.attendances:
            status_info = statuses.get(attendance.status, {})
            lifetime_deductions += status_info.get("weight", 0.0)

        for current_date in dates:
            status = attendance_dict.get((student.id, current_date), "present")
            weight = statuses.get(status, {}).get("weight", 0.0)

            period_deductions += weight
            row.append(statuses.get(status, {}).get("ar", status))

        row.append(f"{period_deductions:g}")
        row.append(f"{student.manual_deduction or 0:g}")
        row.append(f"{max(0, 100 - lifetime_deductions):g}")

        ws.append(row)
        current_row = ws.max_row

        # Apply formatting and colors
        for col_idx, current_date in enumerate(dates, 5):  # Start from column E (index 5)
            status = attendance_dict.get((student.id, current_date), "present")
            cell = ws.cell(row=current_row, column=col_idx)
            cell.fill = status_fills.get(status, status_fills.get("present"))
            cell.font = Font(color="ffffff", size=9)
            cell.alignment = Alignment(horizontal="center", vertical="center")

    # Set column widths
    ws.column_dimensions["A"].width = 20
    ws.column_dimensions["B"].width = 30
    ws.column_dimensions["C"].width = 20
    ws.column_dimensions["D"].width = 15

    # Prepare output
    output = BytesIO()
    wb.save(output)
    output.seek(0)

    return send_file(
        output,
        mimetype="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
        as_attachment=True,
        download_name=f"attendance_{start_date.strftime('%Y%m%d')}_{end_date.strftime('%Y%m%d')}.xlsx",
    )


if __name__ == "__main__":
    app.run(debug=True, host="0.0.0.0", port=5000)
