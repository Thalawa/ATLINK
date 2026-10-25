"""Authentication routes: login, register, logout, password change."""
import math
import threading
from datetime import datetime, timedelta

from flask import Blueprint, render_template, request, jsonify, redirect, url_for, session
from flask_login import login_user, logout_user, login_required, current_user
from models import db, User, College, ROLE_COLLEGE_ADMIN, ROLE_USER
from csrf import csrf_protect

bp = Blueprint("auth", __name__)

# --- Login throttling ----------------------------------------------------------
# The server is reachable by every college on the network: after MAX_FAILED_LOGINS
# failed attempts for one account from one machine within LOGIN_WINDOW, further
# attempts (even with the right password) are refused until the window passes.
# Keyed by (account, client address) so nobody can lock an admin out from another PC.
# In memory: enough for the single server process; cleared on restart.
MAX_FAILED_LOGINS = 5
LOGIN_WINDOW = timedelta(minutes=15)
_failed_logins = {}  # (username, ip) -> [datetime, ...]
_failed_lock = threading.Lock()


def _login_key(username):
    return (str(username).strip().lower(), request.remote_addr or "")


def _recent_failures(key, now):
    """Failures of key still inside the window (drops expired ones)."""
    times = [t for t in _failed_logins.get(key, []) if now - t < LOGIN_WINDOW]
    if times:
        _failed_logins[key] = times
    else:
        _failed_logins.pop(key, None)
    return times


def login_locked_minutes(username):
    """Minutes left before this account may try again from this machine, or 0."""
    now = datetime.now()
    with _failed_lock:
        times = _recent_failures(_login_key(username), now)
    if len(times) < MAX_FAILED_LOGINS:
        return 0
    remaining = LOGIN_WINDOW - (now - times[-MAX_FAILED_LOGINS])
    return max(1, math.ceil(remaining.total_seconds() / 60))


def record_failed_login(username):
    now = datetime.now()
    with _failed_lock:
        key = _login_key(username)
        _recent_failures(key, now)
        _failed_logins.setdefault(key, []).append(now)


def clear_failed_logins(username):
    with _failed_lock:
        _failed_logins.pop(_login_key(username), None)


def is_safe_next_url(target):
    """Allow only local paths like /dashboard, never other hosts (//evil.com, /\\evil.com)."""
    return bool(target) and target.startswith("/") and not target.startswith(("//", "/\\"))


@bp.route("/login", methods=["GET", "POST"])
def login():
    """Handle user login"""
    if request.method == "POST":
        # request.json raises 415 on form posts, so check the content type first
        data = (request.get_json(silent=True) or {}) if request.is_json else request.form
        username = data.get("username")
        password = data.get("password")

        if not username or not password:
            error = "Username and password required"
            if request.is_json:
                return jsonify({"error": error}), 400
            return render_template("login.html", error=error)

        locked = login_locked_minutes(username)
        if locked:
            error = f"محاولات دخول فاشلة كثيرة لهذا الحساب. حاول مرة أخرى بعد {locked} دقيقة."
            if request.is_json:
                return jsonify({"error": error}), 429
            return render_template("login.html", error=error), 429

        user = User.query.filter_by(username=username).first()

        if user and user.check_password(password):
            clear_failed_logins(username)
            login_user(user)
            # Force password change on first login
            if not user.password_changed:
                return redirect(url_for("auth.force_password_change"))
            next_page = request.args.get("next")
            if is_safe_next_url(next_page):
                return redirect(next_page)
            return redirect(url_for("api.dashboard"))
        else:
            record_failed_login(username)  # unknown usernames count too (no account guessing)
            error = "Invalid username or password"
            if request.is_json:
                return jsonify({"error": error}), 401
            return render_template("login.html", error=error)

    return render_template("login.html")


@bp.route("/register", methods=["GET", "POST"])
@csrf_protect
def register():
    """Create a user account.

    - College admin: creates regular users of their own college.
    - Academy admin: creates college admins or users for any college.
    Open self-registration let anyone on the network read all student data.
    New accounts must change their password on first login (password_changed=False).
    """
    can_register = current_user.is_authenticated and (
        current_user.is_college_admin() or current_user.is_academy_admin())
    if not can_register:
        if request.is_json:
            return jsonify({"error": "Admin access required"}), 403
        if current_user.is_authenticated:
            return redirect(url_for("api.dashboard"))
        return redirect(url_for("auth.login", next=url_for("auth.register")))

    is_academy = current_user.is_academy_admin()
    colleges = College.query.order_by(College.id).all() if is_academy else []

    def fail(error, status=400):
        if request.is_json:
            return jsonify({"error": error}), status
        return render_template("register.html", error=error, is_academy=is_academy, colleges=colleges)

    if request.method == "POST":
        data = (request.get_json(silent=True) or {}) if request.is_json else request.form.to_dict()

        username = data.get("username")
        email = data.get("email")
        password = data.get("password")
        password_confirm = data.get("password_confirm")

        if not all([username, email, password, password_confirm]):
            return fail("All fields are required")
        if len(password) < 6:
            return fail("Password must be at least 6 characters")
        if password != password_confirm:
            return fail("Passwords do not match")
        if User.query.filter_by(username=username).first():
            return fail("Username already exists")
        if User.query.filter_by(email=email).first():
            return fail("Email already exists")

        if is_academy:
            role = data.get("role")
            if role not in (ROLE_COLLEGE_ADMIN, ROLE_USER):
                return fail("Invalid role")
            try:
                college = db.session.get(College, int(data.get("college_id")))
            except (TypeError, ValueError):
                college = None
            if college is None:
                return fail("Please choose a college")
            college_id = college.id
        else:
            role, college_id = ROLE_USER, current_user.college_id

        try:
            user = User()
            user.username = username
            user.email = email
            user.set_password(password)
            user.role = role
            user.college_id = college_id
            db.session.add(user)
            db.session.commit()

            message = "Account created successfully! Please log in."
            if request.is_json:
                return jsonify({"message": message}), 201
            return render_template("register.html", success=message, is_academy=is_academy, colleges=colleges)
        except Exception as e:
            db.session.rollback()
            return fail(f"Registration failed: {str(e)}", 500)

    return render_template("register.html", is_academy=is_academy, colleges=colleges)


@bp.route("/logout")
@login_required
def logout():
    """Handle user logout"""
    session.pop("academy_view_college_id", None)  # routes.api.VIEW_COLLEGE_KEY
    logout_user()
    return redirect(url_for("auth.login"))


@bp.route("/force-password-change", methods=["GET", "POST"])
@login_required
def force_password_change():
    """Force user to change password on first login"""
    if current_user.password_changed:
        return redirect(url_for("api.dashboard"))

    if request.method == "POST":
        if request.is_json:
            data = request.get_json()
        else:
            data = request.form.to_dict()

        current_password = data.get("current_password")
        new_password = data.get("new_password")
        confirm_password = data.get("confirm_password")

        if not all([current_password, new_password, confirm_password]):
            error = "جميع الحقول مطلوبة"
            return render_template("force_password.html", error=error)

        if not current_user.check_password(current_password):
            error = "كلمة المرور الحالية غير صحيحة"
            return render_template("force_password.html", error=error)

        if len(new_password) < 6:
            error = "كلمة المرور الجديدة يجب أن تكون 6 أحرف على الأقل"
            return render_template("force_password.html", error=error)

        if new_password != confirm_password:
            error = "كلمات المرور الجديدة غير متطابقة"
            return render_template("force_password.html", error=error)

        if current_password == new_password:
            error = "كلمة المرور الجديدة يجب أن تكون مختلفة عن الحالية"
            return render_template("force_password.html", error=error)

        try:
            current_user.set_password(new_password)
            current_user.password_changed = True
            db.session.commit()
            return redirect(url_for("api.dashboard"))
        except Exception as e:
            db.session.rollback()
            return render_template("force_password.html", error=f"فشل تغيير كلمة المرور: {str(e)}")

    return render_template("force_password.html")


@bp.route("/api/change-password", methods=["POST"])
@login_required
@csrf_protect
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
        current_user.password_changed = True
        db.session.commit()
        return jsonify({"message": "تم تغيير كلمة المرور بنجاح"}), 200
    except Exception as e:
        db.session.rollback()
        return jsonify({"error": f"فشل تغيير كلمة المرور: {str(e)}"}), 500