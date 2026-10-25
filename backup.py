"""Daily database backup to a folder (normally the shared drive).

Settings live in instance/server_config.json next to the database:
    {"backup_dir": "\\\\SERVER\\Share\\AttendanceBackups", "backup_keep_days": 30}

The live database stays on the server's local disk. A backup is taken with
SQLite's online backup API (consistent even while colleges are writing) into a
local temporary file, checked with PRAGMA integrity_check, and only then copied
to the backup folder. Old backups (only files named attendance_YYYY-MM-DD.db)
are removed after backup_keep_days. A failure never stops the application.
"""
import json
import os
import re
import shutil
import sqlite3
import threading
import time
from datetime import date, datetime, timedelta

CONFIG_FILE = "server_config.json"
STATUS_FILE = "backup_status.json"
DEFAULT_CONFIG = {"backup_dir": "", "backup_keep_days": 30}
BACKUP_NAME_RE = re.compile(r"^attendance_(\d{4}-\d{2}-\d{2})\.db$")
RETRY_SECONDS = 3600  # check hourly: retries failures and catches the next day

_lock = threading.Lock()  # one backup at a time (scheduler + "backup now" button)


def config_path(instance_path):
    return os.path.join(instance_path, CONFIG_FILE)


def load_config(instance_path):
    """Read server_config.json; create it with defaults (empty backup_dir) if missing."""
    path = config_path(instance_path)
    if not os.path.exists(path):
        with open(path, "w", encoding="utf-8") as f:
            json.dump(DEFAULT_CONFIG, f, ensure_ascii=False, indent=2)
        return dict(DEFAULT_CONFIG)
    try:
        with open(path, encoding="utf-8") as f:
            data = json.load(f)
    except (OSError, ValueError):
        data = {}
    config = dict(DEFAULT_CONFIG)
    config["backup_dir"] = str(data.get("backup_dir") or "").strip()
    try:
        config["backup_keep_days"] = max(1, int(data.get("backup_keep_days", DEFAULT_CONFIG["backup_keep_days"])))
    except (TypeError, ValueError):
        pass
    return config


def load_status(instance_path):
    try:
        with open(os.path.join(instance_path, STATUS_FILE), encoding="utf-8") as f:
            return json.load(f)
    except (OSError, ValueError):
        return {}


def _save_status(instance_path, status):
    with open(os.path.join(instance_path, STATUS_FILE), "w", encoding="utf-8") as f:
        json.dump(status, f, ensure_ascii=False, indent=2)


def prune_backups(backup_dir, keep_days, today=None):
    """Delete backups older than keep_days. Only attendance_YYYY-MM-DD.db files are touched."""
    today = today or date.today()
    cutoff = today - timedelta(days=keep_days)
    removed = []
    for name in os.listdir(backup_dir):
        m = BACKUP_NAME_RE.match(name)
        if not m:
            continue
        try:
            day = datetime.strptime(m.group(1), "%Y-%m-%d").date()
        except ValueError:
            continue
        if day < cutoff:
            os.remove(os.path.join(backup_dir, name))
            removed.append(name)
    return removed


def run_backup(db_path, instance_path, today=None):
    """Back up db_path into the configured folder. Returns the new status dict
    (also saved to backup_status.json). Never raises."""
    today = today or date.today()
    config = load_config(instance_path)
    status = load_status(instance_path)
    status.update(last_attempt=datetime.now().isoformat(timespec="seconds"),
                  backup_dir=config["backup_dir"], keep_days=config["backup_keep_days"])
    with _lock:
        tmp = os.path.join(instance_path, "backup_in_progress.db")
        try:
            if not config["backup_dir"]:
                raise RuntimeError(f"لم يُحدَّد مجلد النسخ الاحتياطي في {CONFIG_FILE}")
            if not os.path.isdir(config["backup_dir"]):
                raise RuntimeError(f"مجلد النسخ الاحتياطي غير متاح: {config['backup_dir']}")
            # 1) consistent snapshot on the local disk
            if os.path.exists(tmp):
                os.remove(tmp)
            src = sqlite3.connect(db_path, timeout=30)
            dst = sqlite3.connect(tmp)
            try:
                src.backup(dst)
                check = dst.execute("PRAGMA integrity_check").fetchone()[0]
            finally:
                dst.close()
                src.close()
            if check != "ok":
                raise RuntimeError(f"فحص سلامة النسخة فشل: {check}")
            # 2) copy the finished file to the backup folder (temp name, then rename)
            name = f"attendance_{today.isoformat()}.db"
            final = os.path.join(config["backup_dir"], name)
            partial = final + ".partial"
            shutil.copyfile(tmp, partial)
            os.replace(partial, final)
            removed = prune_backups(config["backup_dir"], config["backup_keep_days"], today)
            status.update(ok=True, error=None, last_success=status["last_attempt"], last_file=final,
                          last_day=today.isoformat(), size=os.path.getsize(final), removed_old=removed)
        except Exception as e:  # network share down, disk full, ... : report, never crash the server
            status.update(ok=False, error=str(e))
        finally:
            if os.path.exists(tmp):
                try:
                    os.remove(tmp)
                except OSError:
                    pass
        try:
            _save_status(instance_path, status)
        except OSError:
            pass
    return status


def start_daily_backups(db_path, instance_path):
    """Background thread: back up at start, then once per day; retry hourly on failure."""
    def loop():
        while True:
            status = load_status(instance_path)
            if not (status.get("ok") and status.get("last_day") == date.today().isoformat()):
                status = run_backup(db_path, instance_path)
                if status.get("ok"):
                    print(f"[backup] OK -> {status.get('last_file')}", flush=True)
                else:
                    print(f"[backup] FAILED: {status.get('error')} (retry in 1 hour)", flush=True)
            time.sleep(RETRY_SECONDS)

    thread = threading.Thread(target=loop, name="daily-backup", daemon=True)
    thread.start()
    return thread
