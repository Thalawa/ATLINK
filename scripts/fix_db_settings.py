import sqlite3
import json
import os

# Path to the database
db_path = os.path.join('instance', 'attendance.db')

NEW_CONFIG = {
    "present": {"ar": "حاضر", "en": "Present", "color": "#22c55e", "weight": 0.0},
    "absent": {"ar": "غائب", "en": "Absent", "color": "#ef4444", "weight": 4.0},
    "medical": {"ar": "عيادة", "en": "Medical", "color": "#3b82f6", "weight": 1.0},
    "excused": {"ar": "عارضة", "en": "Excused", "color": "#f59e0b", "weight": 2.0},
    "late": {"ar": "تأخير", "en": "Late", "color": "#8b5cf6", "weight": 0.5},
}

def fix_settings():
    if not os.path.exists(db_path):
        print(f"Database not found at {db_path}")
        return

    try:
        conn = sqlite3.connect(db_path)
        cursor = conn.cursor()

        # Check if table exists
        cursor.execute("SELECT name FROM sqlite_master WHERE type='table' AND name='settings'")
        if not cursor.fetchone():
            print("Table 'settings' does not exist yet (will be created on startup).")
            conn.close()
            return

        # Get existing statuses
        cursor.execute("SELECT value FROM settings WHERE key = 'statuses'")
        row = cursor.fetchone()

        if row:
            current_statuses = json.loads(row[0])
            print("Current settings found. Updating...")
            
            # Update current statuses with new weights and colors
            # We preserve existing custom statuses but fix the standard ones
            for key, config in NEW_CONFIG.items():
                if key in current_statuses:
                    print(f"Updating status: {key}")
                    current_statuses[key]['weight'] = config['weight']
                    current_statuses[key]['color'] = config['color']
                else:
                    print(f"Adding missing standard status: {key}")
                    current_statuses[key] = config
            
            # Also ensure all colors in current_statuses have '#'
            for key in current_statuses:
                color = current_statuses[key].get('color', '')
                if color and not color.startswith('#'):
                    current_statuses[key]['color'] = f"#{color}"

            new_value = json.dumps(current_statuses)
            cursor.execute("UPDATE settings SET value = ? WHERE key = 'statuses'", (new_value,))
        else:
            print("Statuses setting not found. Creating new...")
            cursor.execute("INSERT INTO settings (key, value) VALUES (?, ?)", ('statuses', json.dumps(NEW_CONFIG)))

        conn.commit()
        conn.close()
        print("Database update successful!")

    except Exception as e:
        print(f"An error occurred: {e}")

if __name__ == "__main__":
    fix_settings()
