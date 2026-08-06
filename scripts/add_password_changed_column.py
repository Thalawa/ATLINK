import sqlite3
import os

db_path = os.path.join("instance", "attendance.db")
bak_path = db_path + ".password_col_backup"

if not os.path.exists(db_path):
    print("Database not found yet.")
    exit(0)

conn = sqlite3.connect(db_path)
cursor = conn.cursor()

# Check if table exists
cursor.execute("SELECT name FROM sqlite_master WHERE type='table' AND name='user'")
if not cursor.fetchone():
    print("Table 'user' does not exist yet (will be created on startup).")
    conn.close()
    exit(0)

# Backup
if not os.path.exists(bak_path):
    import shutil
    shutil.copy2(db_path, bak_path)

try:
    conn.execute("ALTER TABLE user ADD COLUMN password_changed BOOLEAN DEFAULT 0")
    print("Column added successfully.")
except sqlite3.OperationalError:
    print("Column password_changed already exists.")
conn.close()