"""Create an academy admin account (academy-wide: unified statuses, accounts, server).

Run once on the academy server; there is no default academy password. The password
is asked interactively (not echoed, not printed) unless --password is given, and
must be changed at the first login. The database must already be initialized
(start the application once).

Usage:
    python scripts/create_academy_admin.py [username] --db PATH [--email EMAIL] [--password PW]
"""
import argparse
import getpass
import os
import sqlite3
import sys

from werkzeug.security import generate_password_hash

MIN_PASSWORD_LENGTH = 6  # same rule as the login/registration forms
ROLE_ACADEMY_ADMIN = "academy_admin"  # models.ROLE_ACADEMY_ADMIN


def create_academy_admin(db_path, username, email, password):
    conn = sqlite3.connect(db_path)
    try:
        cols = [r[1] for r in conn.execute("PRAGMA table_info(user)")]
        if "college_id" not in cols:
            sys.exit("[-] Database not initialized for colleges yet: start the application once first")
        if conn.execute("SELECT 1 FROM user WHERE username = ?", (username,)).fetchone():
            sys.exit(f"[-] Account '{username}' already exists (use reset_admin_password.py to reset it)")
        if conn.execute("SELECT 1 FROM user WHERE email = ?", (email,)).fetchone():
            sys.exit(f"[-] Email '{email}' is already used")
        # college_id NULL: academy accounts belong to no college; password_changed 0: change at first login
        conn.execute(
            "INSERT INTO user (username, password_hash, email, role, password_changed, college_id, created_at) "
            "VALUES (?, ?, ?, ?, 0, NULL, datetime('now'))",
            (username, generate_password_hash(password), email, ROLE_ACADEMY_ADMIN),
        )
        conn.commit()
    finally:
        conn.close()


def main():
    parser = argparse.ArgumentParser(description="Create an academy admin account.")
    parser.add_argument("username", nargs="?", default="academy")
    parser.add_argument("--db", required=True, help="database file, e.g. dist/instance/attendance.db")
    parser.add_argument("--email", help="default: <username>@academy.local")
    parser.add_argument("--password", help="default: ask without echo")
    args = parser.parse_args()

    if not os.path.exists(args.db):
        sys.exit(f"[-] Database not found at: {args.db}")
    password = args.password
    if password is None:
        password = getpass.getpass("Password: ")
        if getpass.getpass("Repeat password: ") != password:
            sys.exit("[-] Passwords do not match")
    if len(password) < MIN_PASSWORD_LENGTH:
        sys.exit(f"[-] Password must be at least {MIN_PASSWORD_LENGTH} characters")

    create_academy_admin(args.db, args.username, args.email or f"{args.username}@academy.local", password)
    print(f"[+] Academy admin '{args.username}' created in '{args.db}'")
    print("[i] The password must be changed at the first login.")


if __name__ == "__main__":
    main()
