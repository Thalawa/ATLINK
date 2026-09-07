"""Reset admin user password in the SQLite database."""
import os
import sys
import sqlite3
from werkzeug.security import generate_password_hash

def reset_password(db_path, username="admin", new_password="admin"):
    if not os.path.exists(db_path):
        print(f"[-] Database not found at: {db_path}")
        return False

    conn = sqlite3.connect(db_path)
    cursor = conn.cursor()
    
    # Check if user table exists
    cursor.execute("SELECT name FROM sqlite_master WHERE type='table' AND name='user'")
    if not cursor.fetchone():
        conn.close()
        return False

    # Check if user exists
    cursor.execute("SELECT id, username FROM user WHERE username = ?", (username,))
    row = cursor.fetchone()
    
    new_hash = generate_password_hash(new_password)
    
    if row:
        user_id = row[0]
        cursor.execute(
            "UPDATE user SET password_hash = ?, role = 'admin', password_changed = 1 WHERE id = ?",
            (new_hash, user_id)
        )
        conn.commit()
        print(f"[+] Password for user '{username}' (ID: {user_id}) in '{db_path}' has been reset to: '{new_password}'")
    else:
        cursor.execute(
            "INSERT INTO user (username, password_hash, email, role, password_changed) VALUES (?, ?, ?, 'admin', 1)",
            (username, new_hash, f"{username}@attendance.local")
        )
        conn.commit()
        print(f"[+] Created new admin user '{username}' in '{db_path}' with password: '{new_password}'")
    
    conn.close()
    return True

if __name__ == "__main__":
    new_pwd = sys.argv[1] if len(sys.argv) > 1 else "admin"
    username = sys.argv[2] if len(sys.argv) > 2 else "admin"
    
    targets = [
        os.path.join("dist", "instance", "attendance.db"),
        os.path.join("instance", "attendance.db")
    ]
    
    for target in targets:
        if os.path.exists(target):
            reset_password(target, username=username, new_password=new_pwd)
