import sqlite3
import os

db_path = os.path.join('instance', 'attendance.db')

def migrate():
    if not os.path.exists(db_path):
        print(f"Database not found at {db_path}")
        return

    try:
        conn = sqlite3.connect(db_path)
        cursor = conn.cursor()

        # Check if column already exists
        cursor.execute("PRAGMA table_info(student)")
        columns = [row[1] for row in cursor.fetchall()]
        
        if 'manual_deduction' not in columns:
            print("Adding manual_deduction column to student table...")
            cursor.execute("ALTER TABLE student ADD COLUMN manual_deduction FLOAT DEFAULT 0.0")
            print("Column added successfully!")
        else:
            print("Column manual_deduction already exists.")

        conn.commit()
        conn.close()
    except Exception as e:
        print(f"Migration failed: {e}")

if __name__ == "__main__":
    migrate()
