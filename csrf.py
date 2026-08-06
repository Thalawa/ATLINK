"""CSRF protection module."""
import secrets
from flask import session, request, jsonify, abort
from functools import wraps


def init_csrf(app):
    """Register CSRF token generation/refresh hooks."""
    @app.before_request
    def ensure_csrf_token():
        if "csrf_token" not in session:
            session["csrf_token"] = secrets.token_hex(32)


def csrf_protect(f):
    """Decorator to require valid CSRF token on state-changing HTTP methods."""
    @wraps(f)
    def decorated(*args, **kwargs):
        if request.method not in ("POST", "PUT", "PATCH", "DELETE"):
            return f(*args, **kwargs)
        from flask import current_app
        if current_app.config.get("TESTING", False):
            return f(*args, **kwargs)
        # Skip CSRF for login/register — user has no session yet
        if request.path in ("/login", "/register"):
            return f(*args, **kwargs)
        if request.is_json:
            token = request.headers.get("X-CSRFToken")
            if not token or token != session.get("csrf_token"):
                return jsonify({"error": "CSRF token missing or invalid"}), 400
        else:
            token = request.form.get("_csrf_token") or request.headers.get("X-CSRFToken")
            if not token or token != session.get("csrf_token"):
                abort(400, description="CSRF token missing or invalid")
        return f(*args, **kwargs)
    return decorated