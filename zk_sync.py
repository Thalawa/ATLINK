"""Read punches from the ZKTime 5.0 database (att2000.mdb) and turn them into attendance.

ZKTime keeps its data in an Access (Jet 4) database. The only driver for it that ships
with every Windows is the 32-bit Jet OLE DB provider, which a 64-bit Python cannot load,
so the database is read by the 32-bit Windows PowerShell (SysWOW64) and the rows come
back as a UTF-8 text file. ZKTime itself is never written to: a copy of the file is read,
so the database ZKTime has open is not locked or changed.

Only "late" is ever written by the sync; a student without a record is shown as present
by the app, and a missing punch is reported but never turned into an absence.
"""
import base64
import os
import re
import shutil
import subprocess
import tempfile
from datetime import datetime, time, timedelta

from routes.api import clean_arabic_text, compact_arabic_text

SOURCE_ZK = "zk"  # Attendance.source of records written by the sync (any other value is manual)
LATE_STATUS = "late"

# ZKTime departments are named "جم 3"; the app's groups are ordinals ("الثالثة")
GROUP_ORDINALS = ["الأولى", "الثانية", "الثالثة", "الرابعة", "الخامسة",
                  "السادسة", "السابعة", "الثامنة", "التاسعة", "العاشرة"]

READ_TIMEOUT_SECONDS = 120


class ZKReadError(Exception):
    """The ZKTime database could not be read; the message is shown to the user."""


# --- Reading att2000.mdb ------------------------------------------------------

_READER_SCRIPT = r"""
$ErrorActionPreference = 'Stop'
$c = New-Object System.Data.OleDb.OleDbConnection ("Provider=Microsoft.Jet.OLEDB.4.0;Data Source=" + '{mdb}')
$c.Open()
$w = New-Object System.IO.StreamWriter('{out}', $false, (New-Object System.Text.UTF8Encoding $false))
function Clean($v) {{ if ($v -is [DBNull]) {{ '' }} else {{ ("$v" -replace "[\t\r\n]", ' ').Trim() }} }}
$cmd = $c.CreateCommand()
$cmd.CommandText = "SELECT u.Badgenumber, u.NAME, d.DEPTNAME FROM USERINFO u LEFT JOIN DEPARTMENTS d ON u.DEFAULTDEPTID = d.DEPTID"
$r = $cmd.ExecuteReader()
while ($r.Read()) {{ $w.WriteLine("U`t" + (Clean $r[0]) + "`t" + (Clean $r[1]) + "`t" + (Clean $r[2])) }}
$r.Close()
$cmd.CommandText = "SELECT STARTTIME, LATEMINUTES FROM SCHCLASS ORDER BY SCHCLASSID"
$r = $cmd.ExecuteReader()
while ($r.Read()) {{
    if (-not ($r[0] -is [DBNull])) {{ $w.WriteLine("S`t" + ([datetime]$r[0]).ToString('HH:mm') + "`t" + (Clean $r[1])) }}
}}
$r.Close()
$cmd.CommandText = "SELECT u.Badgenumber, c.CHECKTIME FROM CHECKINOUT c INNER JOIN USERINFO u ON c.USERID = u.USERID WHERE c.CHECKTIME >= ? AND c.CHECKTIME < ?"
[void]$cmd.Parameters.Add('a', [System.Data.OleDb.OleDbType]::Date)
[void]$cmd.Parameters.Add('b', [System.Data.OleDb.OleDbType]::Date)
$cmd.Parameters[0].Value = [datetime]::ParseExact('{start}', 'yyyy-MM-dd', $null)
$cmd.Parameters[1].Value = [datetime]::ParseExact('{end}', 'yyyy-MM-dd', $null)
$r = $cmd.ExecuteReader()
while ($r.Read()) {{ $w.WriteLine("P`t" + (Clean $r[0]) + "`t" + ([datetime]$r[1]).ToString('yyyy-MM-dd HH:mm:ss')) }}
$r.Close()
$w.Close()
$c.Close()
"""


def _powershell_32():
    """The 32-bit Windows PowerShell (Jet 4.0 exists only for 32-bit processes)."""
    root = os.environ.get("SystemRoot", r"C:\Windows")
    for folder in ("SysWOW64", "System32"):  # System32 is already 32-bit on 32-bit Windows
        path = os.path.join(root, folder, "WindowsPowerShell", "v1.0", "powershell.exe")
        if os.path.isfile(path):
            return path
    raise ZKReadError("لم يُعثر على Windows PowerShell اللازم لقراءة قاعدة بيانات ZKTime")


def _ps_literal(value):
    """Escape a value for a single-quoted PowerShell string."""
    return str(value).replace("'", "''")


def validate_mdb_path(path):
    """Return the normalized path of an existing .mdb file, or raise ZKReadError."""
    path = (path or "").strip().strip('"')
    if not path.lower().endswith(".mdb"):
        raise ZKReadError("يجب أن يكون المسار لملف ‎.mdb (مثل att2000.mdb)")
    if not os.path.isfile(path):
        raise ZKReadError(f"الملف غير موجود على جهاز الخادم: {path}")
    return os.path.abspath(path)


def read_zktime(mdb_path, start_date, end_date):
    """Read employees, the timetable and punches from start_date to end_date (inclusive).

    Returns {"users": [...], "schedules": [...], "punches": [(badge, datetime), ...]}.
    """
    mdb_path = validate_mdb_path(mdb_path)
    work_dir = tempfile.mkdtemp(prefix="zk-sync-")
    try:
        copy_path = os.path.join(work_dir, "att.mdb")
        out_path = os.path.join(work_dir, "out.txt")
        try:
            shutil.copyfile(mdb_path, copy_path)
        except OSError as e:
            raise ZKReadError(f"تعذر نسخ قاعدة بيانات ZKTime: {e}")
        script = _READER_SCRIPT.format(
            mdb=_ps_literal(copy_path), out=_ps_literal(out_path),
            start=start_date.isoformat(), end=(end_date + timedelta(days=1)).isoformat(),
        )
        # -EncodedCommand: no script file, so the execution policy does not apply
        encoded = base64.b64encode(script.encode("utf-16-le")).decode("ascii")
        try:
            proc = subprocess.run(
                [_powershell_32(), "-NoProfile", "-NonInteractive", "-EncodedCommand", encoded],
                capture_output=True, timeout=READ_TIMEOUT_SECONDS,
                creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
            )
        except subprocess.TimeoutExpired:
            raise ZKReadError("استغرقت قراءة قاعدة بيانات ZKTime وقتًا طويلًا")
        if proc.returncode != 0 or not os.path.isfile(out_path):
            detail = proc.stderr.decode("utf-8", "replace").strip().splitlines()
            raise ZKReadError("تعذرت قراءة قاعدة بيانات ZKTime" + (f": {detail[0]}" if detail else ""))
        with open(out_path, encoding="utf-8") as f:
            return parse_reader_output(f.read())
    finally:
        shutil.rmtree(work_dir, ignore_errors=True)


def parse_reader_output(text):
    """Parse the reader's tab-separated lines (U = user, S = timetable, P = punch)."""
    users, schedules, punches = [], [], []
    for line in text.splitlines():
        parts = line.split("\t")
        kind = parts[0]
        if kind == "U" and len(parts) >= 4 and parts[1]:
            users.append({"badge": parts[1], "name": parts[2], "dept": parts[3]})
        elif kind == "S" and len(parts) >= 3:
            late = int(parts[2]) if parts[2].isdigit() else 0
            schedules.append({"start": parts[1], "late_minutes": late})
        elif kind == "P" and len(parts) >= 3 and parts[1]:
            punches.append((parts[1], datetime.strptime(parts[2], "%Y-%m-%d %H:%M:%S")))
    return {"users": users, "schedules": schedules, "punches": punches}


# --- Matching ZKTime employees to students -----------------------------------

def group_number(text):
    """1 for "جم 1" / "الأولى" / "1", else None."""
    text = (text or "").strip()
    digits = re.findall(r"\d+", text)
    if digits:
        return int(digits[0])
    cleaned = clean_arabic_text(text)
    for i, ordinal in enumerate(GROUP_ORDINALS, start=1):
        if clean_arabic_text(ordinal) in cleaned:
            return i
    return None


def zk_group_number(user):
    """Group of a ZKTime employee: from the department ("جم 3"), else the badge (3015 -> 3)."""
    number = group_number(user.get("dept"))
    if number is None:
        badge = user.get("badge", "")
        if badge.isdigit() and len(badge) == 4:
            number = int(badge[0])
    return number


def suggest_matches(zk_users, students):
    """Suggest a student for each ZKTime employee.

    students: [{"id", "name", "group_name"}]. ZKTime cuts names at 24 characters, so a
    ZKTime name matches when it is the start of the student's name; candidates are first
    looked for in the same group. A suggestion is only made when exactly one student fits,
    and a student suggested for two employees is suggested for neither.
    Returns {badge: (student_id, method)}.
    """
    prepared = [{"id": s["id"], "group": group_number(s["group_name"]),
                 "compact": compact_arabic_text(s["name"]),
                 "tokens": clean_arabic_text(s["name"]).split()} for s in students]

    def unique(candidates):
        ids = {c["id"] for c in candidates}
        return ids.pop() if len(ids) == 1 else None

    suggestions = {}
    for user in zk_users:
        target = compact_arabic_text(user["name"])
        if len(target) < 6:
            continue
        group = zk_group_number(user)
        pools = [("group", [p for p in prepared if group is not None and p["group"] == group]),
                 ("any", prepared)]
        found = None
        for scope, pool in pools:
            for method, test in (
                ("exact", lambda p: p["compact"] == target),
                ("prefix", lambda p: p["compact"].startswith(target)),
            ):
                student_id = unique([p for p in pool if test(p)])
                if student_id is not None:
                    found = (student_id, f"{method}_{scope}")
                    break
            if found:
                break
        if not found:
            # Spelling differences: all whole words of the ZKTime name (its last word may be
            # cut off) appear in the student's name, within the same group only.
            words = clean_arabic_text(user["name"]).split()[:-1]
            if len(words) >= 3 and group is not None:
                student_id = unique([p for p in pools[0][1] if set(words) <= set(p["tokens"])])
                if student_id is not None:
                    found = (student_id, "words_group")
        if found:
            suggestions[user["badge"]] = found

    counts = {}
    for student_id, _ in suggestions.values():
        counts[student_id] = counts.get(student_id, 0) + 1
    return {badge: s for badge, s in suggestions.items() if counts[s[0]] == 1}


# --- Turning punches into statuses -------------------------------------------

def parse_hhmm(value):
    """time for "08:00", or raise ValueError."""
    if not isinstance(value, str) or not re.fullmatch(r"\d{1,2}:\d{2}", value.strip()):
        raise ValueError(value)
    hours, minutes = map(int, value.strip().split(":"))
    return time(hours, minutes)


def first_check_ins(punches, cutoff):
    """{(badge, date): first punch time} for punches before the check-in cutoff.

    A punch after the cutoff is a departure (or a forgotten morning punch), not a late arrival.
    """
    first = {}
    for badge, moment in punches:
        if moment.time() >= cutoff:
            continue
        key = (badge, moment.date())
        if key not in first or moment.time() < first[key]:
            first[key] = moment.time()
    return first


def is_late(check_in, start, grace_minutes):
    """Late when the first punch is after the start time plus the grace minutes."""
    limit = (datetime.combine(datetime.min, start) + timedelta(minutes=grace_minutes)).time()
    return check_in > limit


def working_days(punches):
    """Days on which anyone punched; other days (weekends, holidays) are left untouched."""
    return sorted({moment.date() for _, moment in punches})
