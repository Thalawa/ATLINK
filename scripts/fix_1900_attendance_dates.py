"""Move attendance records imported with year 1900 to the correct year.

Older versions of /api/import-excel parsed column headers like "20/7" without a
year, so Python stored them as 1900-07-20. Those records never show up in any
date range but still count toward each student's total deductions.

For every 1900 record:
  - if the student has no record on the same day/month in the target year,
    the record's year is changed to the target year;
  - otherwise the record already in the target year is kept and the 1900
    duplicate is deleted.

Dry run by default; pass --apply to write. Everything runs in one transaction.

Usage:
    python scripts/fix_1900_attendance_dates.py <db_path> --year 2026 [--apply]
"""
import argparse
import sqlite3
import sys


def summarize(conn):
    return conn.execute(
        "SELECT substr(date, 1, 4) AS y, COUNT(*) FROM attendance GROUP BY y ORDER BY y"
    ).fetchall()


def main():
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("db_path")
    parser.add_argument("--year", type=int, required=True)
    parser.add_argument("--apply", action="store_true", help="write changes (default: dry run)")
    args = parser.parse_args()

    if not 2000 <= args.year <= 2100:
        sys.exit("year must be between 2000 and 2100")

    conn = sqlite3.connect(args.db_path)
    conn.execute("PRAGMA foreign_keys = ON")
    print("Before:", summarize(conn))

    rows = conn.execute(
        "SELECT id, student_id, date FROM attendance WHERE date LIKE '1900-%'"
    ).fetchall()
    to_move, to_delete = [], []
    for att_id, student_id, old_date in rows:
        new_date = f"{args.year}{old_date[4:]}"
        clash = conn.execute(
            "SELECT 1 FROM attendance WHERE student_id = ? AND date = ?", (student_id, new_date)
        ).fetchone()
        if clash:
            to_delete.append(att_id)
        else:
            to_move.append((new_date, att_id))

    print(f"1900 records: {len(rows)} -> move to {args.year}: {len(to_move)}, "
          f"delete (already recorded in {args.year}): {len(to_delete)}")

    if not args.apply:
        print("Dry run: nothing written. Re-run with --apply to write.")
        return

    with conn:  # single transaction, rolled back on any error
        conn.executemany("UPDATE attendance SET date = ? WHERE id = ?", to_move)
        conn.executemany("DELETE FROM attendance WHERE id = ?", [(i,) for i in to_delete])
    print("After: ", summarize(conn))
    print("integrity_check:", conn.execute("PRAGMA integrity_check").fetchone()[0])


if __name__ == "__main__":
    main()
