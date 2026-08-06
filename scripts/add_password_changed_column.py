import sqlite3
import os

db_path = r"D:\MY WORK\attendance-app\instance\attendance.db"
bak_path = db_path + ".password_col_backup"

if not os.path.exists(db_path):
    print("DB not found.")
    exit(0)

# Backup
if not os.path.exists(bak_path):
    import shutil
    shutil.copy2(db_path, bak_path)
    print(f"Backup created: {bak_path}")

conn = sqlite3.connect(db_path)
try:
    conn.execute("ALTER TABLE user ADD COLUMN password_changed BOOLEAN DEFAULT 0")
    print("Column added successfully.")
except sqlite3.OperationalError as e:
    print(f"Skipped: {e}")
conn.close()