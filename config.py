"""Shared configuration (status definitions, decorators)."""
import json
import re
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


def college_admin_required(f):
    """Decorator: only a college admin may edit students/attendance (of their own college)."""
    @wraps(f)
    def decorated_function(*args, **kwargs):
        if not current_user.is_authenticated or not current_user.is_college_admin():
            return jsonify({"error": "College admin access required"}), 403
        return f(*args, **kwargs)
    return decorated_function


def academy_admin_required(f):
    """Decorator: academy-wide settings (statuses, server) are for the academy admin only."""
    @wraps(f)
    def decorated_function(*args, **kwargs):
        if not current_user.is_authenticated or not current_user.is_academy_admin():
            return jsonify({"error": "Academy admin access required"}), 403
        return f(*args, **kwargs)
    return decorated_function


# Countries whose students are reported as foreign ("وافدون"); everyone else counts as Egyptian.
# Single source for the college daily report (sent to the page) and the academy dashboard.
FOREIGN_COUNTRIES = [
    "السعودية", "الإمارات", "الأردن", "الكويت", "قطر", "البحرين", "عمان", "اليمن",
    "العراق", "سوريا", "لبنان", "ليبيا", "تونس", "الجزائر", "المغرب", "السودان",
    "الصومال", "فلسطين", "تنزانيا", "أريتريا", "جيبوتي", "موريتانيا", "جزر القمر", "مالي",
    "النيجر", "تشاد", "السنغال", "غامبيا", "غينيا", "سيراليون", "ليبيريا", "غانا",
    "نيجيريا", "الكاميرون", "أوغندا", "كينيا", "رواندا", "بوروندي", "زامبيا", "زيمبابوي",
    "موزمبيق", "مدغشقر", "ملاوي", "بوتسوانا", "ناميبيا", "أنغولا", "أستراليا", "كندا",
    "أمريكا", "بريطانيا", "فرنسا", "ألمانيا", "إيطاليا", "إسبانيا", "البرتغال", "هولندا",
    "بلجيكا", "السويد", "النرويج", "الدنمارك", "فنلندا", "سويسرا", "النمسا", "اليونان",
    "تركيا", "إيران", "باكستان", "أفغانستان", "الهند", "بنجلاديش", "سريلانكا", "نيبال",
    "ميانمار", "تايلاند", "ماليزيا", "إندونيسيا", "الفلبين", "فييتنام", "كمبوديا", "لاوس",
    "سنغافورة", "كوريا", "اليابان", "الصين", "منغوليا", "روسيا", "أوكرانيا", "بولندا",
    "التشيك", "رومانيا", "بلغاريا", "صربيا", "كرواتيا", "سلوفينيا", "أيسلندا", "أيرلندا",
]


def is_foreign_country(country):
    """Same rule as the original page code: whole-word match, or substring for multi-word names."""
    if not country or not str(country).strip():
        return False
    normalized = str(country).lower().strip()
    words = re.split(r"[\s/\-,().:]+", normalized)
    for c in FOREIGN_COUNTRIES:
        c_lower = c.lower()
        if (c_lower in normalized) if " " in c_lower else (c_lower in words):
            return True
    return False
