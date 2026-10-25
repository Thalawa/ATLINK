"""Database models for the attendance system."""
from flask_sqlalchemy import SQLAlchemy
from flask_login import UserMixin
from werkzeug.security import generate_password_hash
from datetime import datetime, timezone

db = SQLAlchemy()

ROLE_ACADEMY_ADMIN = "academy_admin"
ROLE_COLLEGE_ADMIN = "college_admin"
ROLE_USER = "user"


def utcnow():
    """Naive UTC timestamp, same stored format as the deprecated datetime.utcnow()."""
    return datetime.now(timezone.utc).replace(tzinfo=None)


class College(db.Model):
    """A college of the academy; students and college users belong to exactly one."""

    id = db.Column(db.Integer, primary_key=True)
    name = db.Column(db.String(100), unique=True, nullable=False)
    header_line = db.Column(db.String(150), nullable=True)     # report header, e.g. the academy name
    director_name = db.Column(db.String(150), nullable=True)   # report signature
    director_title = db.Column(db.String(150), nullable=True)
    report_title = db.Column(db.String(200), nullable=True)    # daily report title
    created_at = db.Column(db.DateTime, default=utcnow)


class User(UserMixin, db.Model):
    """Model for user authentication"""

    id = db.Column(db.Integer, primary_key=True)
    username = db.Column(db.String(80), unique=True, nullable=False)
    password_hash = db.Column(db.String(255), nullable=False)
    email = db.Column(db.String(120), unique=True, nullable=False)
    role = db.Column(db.String(20), default=ROLE_USER)  # academy_admin / college_admin / user
    password_changed = db.Column(db.Boolean, default=False)  # forced password change on first login
    # NULL only for academy-level accounts (added in a later stage)
    college_id = db.Column(db.Integer, db.ForeignKey("college.id"), nullable=True, index=True)
    created_at = db.Column(db.DateTime, default=utcnow)

    college = db.relationship("College", lazy=True)

    def set_password(self, password):
        """Hash and set password"""
        self.password_hash = generate_password_hash(password)

    def check_password(self, password):
        """Check if provided password matches hash"""
        from werkzeug.security import check_password_hash
        return check_password_hash(self.password_hash, password)

    def is_academy_admin(self):
        """Academy management: unified statuses, accounts, server; no student/attendance edits."""
        return self.role == ROLE_ACADEMY_ADMIN

    def is_college_admin(self):
        """Edits students and attendance of their own college."""
        return self.role == ROLE_COLLEGE_ADMIN and self.college_id is not None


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
    bio_data = db.Column(db.Text, nullable=True)  # JSON-encoded extra bio fields (military_id, national_id, phone, address, etc.)
    photo = db.Column(db.Text, nullable=True)  # Base64 data URI or image URL
    college_id = db.Column(db.Integer, db.ForeignKey("college.id"), nullable=True, index=True)
    zk_badge = db.Column(db.String(20), nullable=True, index=True)  # attendance number in ZKTime
    created_at = db.Column(db.DateTime, default=utcnow)

    attendances = db.relationship(
        "Attendance", backref="student", lazy=True, cascade="all, delete-orphan"
    )


class Attendance(db.Model):
    """Model for attendance records"""

    id = db.Column(db.Integer, primary_key=True)
    student_id = db.Column(db.Integer, db.ForeignKey("student.id"), nullable=False)
    date = db.Column(db.Date, nullable=False)
    status = db.Column(db.String(20), nullable=False, default="present")
    source = db.Column(db.String(10), nullable=True)  # "zk" = written by the ZKTime sync, else manual

    __table_args__ = (
        db.UniqueConstraint("student_id", "date", name="unique_attendance"),
    )


class AuditLog(db.Model):
    """Model for audit trail"""

    id = db.Column(db.Integer, primary_key=True)
    user_id = db.Column(db.Integer, db.ForeignKey("user.id"), nullable=True)
    action = db.Column(db.String(50), nullable=False)
    target_type = db.Column(db.String(50), nullable=False)
    target_id = db.Column(db.Integer, nullable=True)
    old_value = db.Column(db.Text, nullable=True)
    new_value = db.Column(db.Text, nullable=True)
    created_at = db.Column(db.DateTime, default=utcnow)

    user = db.relationship("User", backref="audit_logs", lazy=True)
