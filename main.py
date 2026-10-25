"""Application factory for the attendance system."""
import os
import secrets
import sys

import json
from flask import Flask
from flask_login import LoginManager

from csrf import init_csrf


def resource_path(relative_path):
    """Get absolute path to resource, works for dev and for PyInstaller."""
    try:
        base_path = sys._MEIPASS
    except Exception:
        base_path = os.path.dirname(os.path.abspath(__file__))
    return os.path.join(base_path, relative_path)


def get_instance_path():
    """Get instance folder path next to exe or in dev."""
    if getattr(sys, 'frozen', False):
        return os.path.join(os.path.dirname(sys.executable), 'instance')
    return os.path.join(os.path.dirname(os.path.abspath(__file__)), 'instance')


def load_or_create_secret_key(instance_path):
    """Return the session signing key stored in instance/secret_key, creating it on first run."""
    key_file = os.path.join(instance_path, "secret_key")
    if os.path.exists(key_file):
        with open(key_file, "r", encoding="utf-8") as f:
            key = f.read().strip()
        if key:
            return key
    key = secrets.token_hex(32)
    fd = os.open(key_file, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
    with os.fdopen(fd, "w", encoding="utf-8") as f:
        f.write(key)
    return key


def create_app(test_config=None):
    """Create and configure the Flask application.

    test_config overrides settings before the database is bound, so tests
    can use an in-memory database instead of instance/attendance.db.
    """
    instance_path = get_instance_path()
    if not os.path.exists(instance_path):
        os.makedirs(instance_path)

    app = Flask(
        __name__,
        template_folder=resource_path('templates'),
        static_folder=resource_path('static'),
    )
    app.config["SQLALCHEMY_DATABASE_URI"] = f"sqlite:///{os.path.join(instance_path, 'attendance.db')}"
    app.config["INSTANCE_PATH"] = instance_path  # server_config.json / backup status live here
    app.config["SQLALCHEMY_TRACK_MODIFICATIONS"] = False
    if os.environ.get("SECRET_KEY"):
        app.config["SECRET_KEY"] = os.environ["SECRET_KEY"]
    elif not (test_config and "SECRET_KEY" in test_config):
        app.config["SECRET_KEY"] = load_or_create_secret_key(instance_path)
    # Reject oversized uploads early (Excel sheets and compressed photos are far smaller)
    app.config["MAX_CONTENT_LENGTH"] = 10 * 1024 * 1024
    if test_config:
        app.config.update(test_config)

    from models import db
    db.init_app(app)
    configure_sqlite(app)

    login_manager = LoginManager()
    login_manager.init_app(app)
    login_manager.login_view = "auth.login"
    login_manager.login_message = "Please log in to access this page."

    @login_manager.user_loader
    def load_user(user_id):
        from models import db, User
        return db.session.get(User, int(user_id))

    # CSRF
    init_csrf(app)

    # Accounts with a temporary password (new, reset, or never changed) may only
    # change it or log out. Redirecting once after login was not enough: any other
    # URL could be opened directly with the temporary password.
    PASSWORD_CHANGE_ALLOWED = {"auth.force_password_change", "auth.change_password",
                               "auth.logout", "auth.login", "static"}

    @app.before_request
    def require_password_change():
        from flask import request, redirect, url_for, jsonify
        from flask_login import current_user
        if not current_user.is_authenticated or current_user.password_changed:
            return None
        if request.endpoint in PASSWORD_CHANGE_ALLOWED:
            return None
        if request.path.startswith("/api/"):
            return jsonify({"error": "يجب تغيير كلمة المرور أولًا"}), 403
        return redirect(url_for("auth.force_password_change"))

    # Register blueprints
    from routes.auth import bp as auth_bp
    from routes.api import bp as api_bp
    from routes.academy import bp as academy_bp
    from routes.zk import bp as zk_bp
    app.register_blueprint(auth_bp)
    app.register_blueprint(api_bp)
    app.register_blueprint(academy_bp)
    app.register_blueprint(zk_bp)

    @app.errorhandler(413)
    def request_too_large(e):
        from flask import jsonify
        limit_mb = app.config["MAX_CONTENT_LENGTH"] // (1024 * 1024)
        return jsonify({"error": f"حجم الملف كبير جدًا (الحد الأقصى {limit_mb} ميجابايت)"}), 413

    # Make CSRF token available in all templates
    @app.context_processor
    def inject_csrf_token():
        from flask import session
        return dict(csrf_token=session.get("csrf_token", ""))

    return app


def run_server(app):
    """Serve the app with waitress (production server, several colleges at once).

    ATTENDANCE_DEBUG=1 uses Flask's development server instead; it exposes the
    Werkzeug debugger (remote code execution), so it is for development only.
    Listens on all interfaces by default so the colleges can connect over the
    network; override with ATTENDANCE_HOST / ATTENDANCE_PORT.
    """
    debug = os.environ.get("ATTENDANCE_DEBUG") == "1"
    host = os.environ.get("ATTENDANCE_HOST", "0.0.0.0")
    port = int(os.environ.get("ATTENDANCE_PORT", "5000"))
    if debug:
        app.run(debug=True, host=host, port=port)
        return

    import socket
    from waitress import serve
    shown = socket.gethostname() if host == "0.0.0.0" else host
    print("=" * 60)
    print(" Attendance System is running")
    print(f" Colleges open:  http://{shown}:{port}")
    print(f" On this PC:     http://127.0.0.1:{port}")
    print(" Keep this window open; close it to stop the server.")
    print("=" * 60, flush=True)
    from backup import start_daily_backups
    start_daily_backups(database_file(app), app.config["INSTANCE_PATH"])
    serve(app, host=host, port=port, threads=8)


def database_file(app):
    """Path of the SQLite database file, or None for an in-memory database."""
    uri = app.config.get("SQLALCHEMY_DATABASE_URI", "")
    path = uri[len("sqlite:///"):] if uri.startswith("sqlite:///") else ""
    return path if path and path != ":memory:" else None


def configure_sqlite(app):
    """Settings for several colleges writing at the same time.

    WAL lets readers work while one connection writes; busy_timeout makes a
    writer wait for the lock instead of failing at once with "database is locked".
    """
    from sqlalchemy import event
    from models import db

    with app.app_context():
        engine = db.engine
        if engine.dialect.name != "sqlite":
            return

        @event.listens_for(engine, "connect")
        def _sqlite_pragmas(dbapi_conn, _record):
            cursor = dbapi_conn.cursor()
            cursor.execute("PRAGMA busy_timeout = 15000")
            if engine.url.database not in (None, "", ":memory:"):
                cursor.execute("PRAGMA journal_mode = WAL")
            cursor.close()


# The original single-college installation; its report header/signature were
# previously hard-coded in templates/index.html.
DEFAULT_COLLEGE = {
    "name": "كلية الحرب العليا",
    "header_line": "الأكاديمية العسكرية للدراسات العليا والإستراتيجية",
    "director_name": "لواء أح / أسامة مصطفى على",
    "director_title": "مدير كلية الحرب العليا",
    "report_title": "يومية تمام الدارسين للدورة (50) حرب عليا",
}


def ensure_default_college():
    """On the first run without any college, create the original college and attach
    all existing students and users to it. Returns that college, or None if colleges
    already exist (so later academy accounts with no college are never reassigned).
    """
    from models import db, College, Student, User

    if College.query.first() is not None:
        return None
    college = College(**DEFAULT_COLLEGE)
    db.session.add(college)
    db.session.flush()
    Student.query.filter(Student.college_id.is_(None)).update({"college_id": college.id})
    User.query.filter(User.college_id.is_(None)).update({"college_id": college.id})
    db.session.commit()
    return college


def init_db(app):
    """Initialize database with default settings and auto-migrate missing columns if needed."""
    import sqlite3
    from models import db, User, Settings, ROLE_COLLEGE_ADMIN

    with app.app_context():
        # Auto-migrate SQLite schema for missing columns in existing databases
        db_uri = app.config.get("SQLALCHEMY_DATABASE_URI", "")
        if db_uri.startswith("sqlite:///"):
            db_file = db_uri.replace("sqlite:///", "")
            if os.path.exists(db_file):
                try:
                    conn = sqlite3.connect(db_file)
                    cursor = conn.cursor()
                    # Check 'user' table columns
                    cursor.execute("SELECT name FROM sqlite_master WHERE type='table' AND name='user'")
                    if cursor.fetchone():
                        cursor.execute("PRAGMA table_info(user)")
                        user_cols = [row[1] for row in cursor.fetchall()]
                        if "password_changed" not in user_cols:
                            cursor.execute("ALTER TABLE user ADD COLUMN password_changed BOOLEAN DEFAULT 0")
                            conn.commit()
                        if "college_id" not in user_cols:
                            cursor.execute("ALTER TABLE user ADD COLUMN college_id INTEGER REFERENCES college(id)")
                            conn.commit()
                    # Check 'student' table columns
                    cursor.execute("SELECT name FROM sqlite_master WHERE type='table' AND name='student'")
                    if cursor.fetchone():
                        cursor.execute("PRAGMA table_info(student)")
                        student_cols = [row[1] for row in cursor.fetchall()]
                        if "manual_deduction" not in student_cols:
                            cursor.execute("ALTER TABLE student ADD COLUMN manual_deduction FLOAT DEFAULT 0.0")
                            conn.commit()
                        if "bio_data" not in student_cols:
                            cursor.execute("ALTER TABLE student ADD COLUMN bio_data TEXT")
                            conn.commit()
                        if "photo" not in student_cols:
                            cursor.execute("ALTER TABLE student ADD COLUMN photo TEXT")
                            conn.commit()
                        if "college_id" not in student_cols:
                            cursor.execute("ALTER TABLE student ADD COLUMN college_id INTEGER REFERENCES college(id)")
                            conn.commit()
                        if "zk_badge" not in student_cols:
                            cursor.execute("ALTER TABLE student ADD COLUMN zk_badge VARCHAR(20)")
                            cursor.execute("CREATE INDEX IF NOT EXISTS ix_student_zk_badge ON student (zk_badge)")
                            conn.commit()
                    # Check 'attendance' table columns
                    cursor.execute("SELECT name FROM sqlite_master WHERE type='table' AND name='attendance'")
                    if cursor.fetchone():
                        cursor.execute("PRAGMA table_info(attendance)")
                        if "source" not in [row[1] for row in cursor.fetchall()]:
                            cursor.execute("ALTER TABLE attendance ADD COLUMN source VARCHAR(10)")
                            conn.commit()
                    # Check 'college' table columns
                    cursor.execute("SELECT name FROM sqlite_master WHERE type='table' AND name='college'")
                    if cursor.fetchone():
                        cursor.execute("PRAGMA table_info(college)")
                        if "report_title" not in [row[1] for row in cursor.fetchall()]:
                            cursor.execute("ALTER TABLE college ADD COLUMN report_title VARCHAR(200)")
                            conn.commit()
                    conn.close()
                except Exception as e:
                    print(f"[Warning] SQLite auto-migration note: {e}")

        db.create_all()
        from config import STATUSES_CONFIG
        if not Settings.query.filter_by(key="statuses").first():
            settings = Settings(key="statuses", value=json.dumps(STATUSES_CONFIG))
            db.session.add(settings)
            db.session.commit()

        default_college = ensure_default_college()

        # Single-college versions had one "admin" role; it becomes the college admin role.
        # Academy admins are never created automatically (scripts/create_academy_admin.py).
        if User.query.filter_by(role="admin").update({"role": ROLE_COLLEGE_ADMIN}):
            db.session.commit()

        if not User.query.filter_by(username="admin").first():
            admin = User()
            admin.username = "admin"
            admin.email = "admin@attendance.local"
            admin.set_password("admin")
            admin.role = ROLE_COLLEGE_ADMIN
            admin.college_id = default_college.id if default_college else None
            db.session.add(admin)
            db.session.commit()
            print("[OK] Database initialized successfully!")
            print("Default admin user created. Username: admin, Password: admin")
            print("[WARNING] CHANGE THE DEFAULT PASSWORD IMMEDIATELY!")