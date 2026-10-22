"""Reset (or create) an admin account's password in the SQLite database.

The password is asked interactively (not echoed, not printed) unless --password
is given, and the user must change it at the next login.

Usage:
    python scripts/reset_admin_password.py [username] [--db PATH] [--password PW]

Without --db, both dist/instance/attendance.db and instance/attendance.db are
updated when they exist.
"""
import argparse
import getpass
import os
import sqlite3
import sys

from werkzeug.security import generate_password_hash

MIN_PASSWORD_LENGTH = 6  # same rule as the login/registration forms


def reset_password(db_path, username, new_password):
    if not os.path.exists(db_path):
        print(f"[-] Database not found at: {db_path}")
        return False

    conn = sqlite3.connect(db_path)
    try:
        cursor = conn.cursor()
        cursor.execute("SELECT name FROM sqlite_master WHERE type='table' AND name='user'")
        if not cursor.fetchone():
            print(f"[-] No user table in: {db_path}")
            return False

        cursor.execute("SELECT id FROM user WHERE username = ?", (username,))
        row = cursor.fetchone()
        new_hash = generate_password_hash(new_password)

        # password_changed = 0 forces a password change at the next login
        if row:
            cursor.execute(
                "UPDATE user SET password_hash = ?, role = 'admin', password_changed = 0 WHERE id = ?",
                (new_hash, row[0]),
            )
            print(f"[+] Password reset for '{username}' (ID: {row[0]}) in '{db_path}'")
        else:
            cursor.execute(
                "INSERT INTO user (username, password_hash, email, role, password_changed, created_at) "
                "VALUES (?, ?, ?, 'admin', 0, datetime('now'))",
                (username, new_hash, f"{username}@attendance.local"),
            )
            print(f"[+] Created admin '{username}' in '{db_path}'")
        conn.commit()
        return True
    finally:
        conn.close()


def main():
    parser = argparse.ArgumentParser(description="Reset an admin password (must be changed at next login).")
    parser.add_argument("username", nargs="?", default="admin")
    parser.add_argument("--db", help="database file (default: dist/instance and instance)")
    parser.add_argument("--password", help="new password (default: ask without echo)")
    args = parser.parse_args()

    password = args.password
    if password is None:
        password = getpass.getpass("New password: ")
        if getpass.getpass("Repeat password: ") != password:
            sys.exit("[-] Passwords do not match")
    if len(password) < MIN_PASSWORD_LENGTH:
        sys.exit(f"[-] Password must be at least {MIN_PASSWORD_LENGTH} characters")

    targets = [args.db] if args.db else [
        os.path.join("dist", "instance", "attendance.db"),
        os.path.join("instance", "attendance.db"),
    ]
    done = [t for t in targets if os.path.exists(t) and reset_password(t, args.username, password)]
    if not done:
        sys.exit("[-] No database updated")
    print("[i] The user must change this password at the next login.")


if __name__ == "__main__":
    main()
