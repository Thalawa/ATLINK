"""Shared configuration (status definitions, decorators)."""
import json
from typing import Dict
from functools import wraps
from flask_login import current_user
from flask import jsonify
from models import Settings

# Attendance status configurations with display names, colors, and weights
STATUSES_CONFIG = {
    "present": {"ar": "حاضر", "en": "Present", "color": "#22c55e", "weight": 0.0},
    "absent": {"ar": "غائب", "en": "Absent", "color": "#ef4444", "weight": 4.0},
    "medical": {"ar": "عيادة", "en": "Medical", "color": "#3b82f6", "weight": 1.0},
    "excused": {"ar": "عارضة", "en": "Excused", "color": "#f59e0b", "weight": 2.0},
    "late": {"ar": "تأخير", "en": "Late", "color": "#8b5cf6", "weight": 0.5},
}


def get_statuses() -> Dict:
    """Retrieve current status configuration from database or return defaults"""
    settings = Settings.query.filter_by(key="statuses").first()
    if settings:
        try:
            return json.loads(settings.value)
        except json.JSONDecodeError:
            return STATUSES_CONFIG
    return STATUSES_CONFIG


def admin_required(f):
    """Decorator to require admin role"""
    @wraps(f)
    def decorated_function(*args, **kwargs):
        if not current_user.is_authenticated or not current_user.is_admin():
            return jsonify({"error": "Admin access required"}), 403
        return f(*args, **kwargs)
    return decorated_function