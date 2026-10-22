"""Merge students registered twice under spelling variants (same logic as the dashboard button).

Dry run by default: prints the plan. Pass --apply to write (single transaction).

Usage:
    python scripts/merge_duplicate_students.py <db_path> [--apply]
"""
import argparse
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from main import create_app  # noqa: E402
from models import db, Student, Attendance  # noqa: E402
from routes.api import plan_duplicate_merges, apply_duplicate_merges  # noqa: E402


def describe(s):
    bio = ", bio" if s["has_bio"] else ""
    return f'#{s["id"]} {s["rank"]} / {s["name"]} [{s["group_name"]}] (attendance: {s["attendance_count"]}{bio})'


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("db_path")
    parser.add_argument("--apply", action="store_true")
    args = parser.parse_args()

    db_path = os.path.abspath(args.db_path)
    if not os.path.exists(db_path):
        sys.exit(f"not found: {db_path}")
    app = create_app({"SQLALCHEMY_DATABASE_URI": f"sqlite:///{db_path}", "SECRET_KEY": "merge-script"})

    with app.app_context():
        before = (Student.query.count(), Attendance.query.count())
        # Duplicates are only searched within one college (same name in two colleges = two people)
        plan = {"merges": [], "skipped": []}
        college_ids = [c for (c,) in db.session.query(Student.college_id).distinct()]
        for college_id in college_ids:
            part = plan_duplicate_merges(Student.query.filter(
                Student.college_id.is_(None) if college_id is None else Student.college_id == college_id))
            plan["merges"] += part["merges"]
            plan["skipped"] += part["skipped"]
        for m in plan["merges"]:
            print("KEEP   ", describe(m["keep"]))
            for r in m["remove"]:
                print("  MERGE", describe(r))
        for s in plan["skipped"]:
            print("SKIP   ", " | ".join(describe(x) for x in s["students"]), "->", "; ".join(s["reasons"]))
        print(f"\nmerges: {len(plan['merges'])}, skipped: {len(plan['skipped'])}")
        print(f"before: students={before[0]}, attendance={before[1]}")

        if not args.apply:
            print("Dry run: nothing written. Re-run with --apply to write.")
            return
        try:
            removed = apply_duplicate_merges(plan["merges"])
            db.session.commit()
        except Exception:
            db.session.rollback()
            raise
        print(f"removed {removed} duplicate records")
        print(f"after:  students={Student.query.count()}, attendance={Attendance.query.count()}")


if __name__ == "__main__":
    main()
