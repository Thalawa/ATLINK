import atexit
import json
import os
import shutil
import tempfile
import unittest
from datetime import date, datetime, time
from unittest import mock

from main import create_app
from models import db, Attendance, College, Settings, Student, User
import zk_sync

TEST_INSTANCE = tempfile.mkdtemp(prefix="attendance-test-zk-")
atexit.register(shutil.rmtree, TEST_INSTANCE, ignore_errors=True)
app = create_app({
    "TESTING": True,
    "SQLALCHEMY_DATABASE_URI": "sqlite:///:memory:",
    "SECRET_KEY": "test-secret-key",
    "INSTANCE_PATH": TEST_INSTANCE,
})

MDB = os.path.join(TEST_INSTANCE, "att2000.mdb")
open(MDB, "wb").close()

ZK_USERS = [
    {"badge": "1001", "name": "احمد محمد علي حسن ابراه", "dept": "جم 1"},   # cut at 24 chars
    {"badge": "2001", "name": "محمود سيد احمد", "dept": "جم 2"},
    {"badge": "2002", "name": "مجهول غير موجود", "dept": "جم 2"},
]


def punches(*rows):
    return [(badge, datetime.strptime(moment, "%Y-%m-%d %H:%M")) for badge, moment in rows]


class PureFunctionsTest(unittest.TestCase):
    def test_parse_reader_output(self):
        data = zk_sync.parse_reader_output(
            "U\t1001\tاحمد\tجم 1\nS\t08:00\t15\nP\t1001\t2026-10-20 07:55:01\nP\t\t2026-10-20 08:00:00\n")
        self.assertEqual(data["users"], [{"badge": "1001", "name": "احمد", "dept": "جم 1"}])
        self.assertEqual(data["schedules"], [{"start": "08:00", "late_minutes": 15}])
        self.assertEqual(data["punches"], [("1001", datetime(2026, 10, 20, 7, 55, 1))])

    def test_group_numbers(self):
        self.assertEqual(zk_sync.group_number("جم 3"), 3)
        self.assertEqual(zk_sync.group_number("الثالثة"), 3)
        self.assertEqual(zk_sync.group_number("الاولى"), 1)
        self.assertIsNone(zk_sync.group_number("الدورة"))
        self.assertEqual(zk_sync.zk_group_number({"badge": "5012", "dept": "الدورة"}), 5)

    def test_suggest_matches_prefix_group_and_ambiguity(self):
        students = [
            {"id": 1, "name": "أحمد محمد علي حسن ابراهيم", "group_name": "الأولى"},
            {"id": 2, "name": "محمود سيد احمد", "group_name": "الثانية"},
            {"id": 3, "name": "محمود سيد احمد", "group_name": "الثالثة"},
        ]
        result = zk_sync.suggest_matches(ZK_USERS, students)
        self.assertEqual(result["1001"], (1, "prefix_group"))
        self.assertEqual(result["2001"], (2, "exact_group"))  # same name in group 3 is ignored
        self.assertNotIn("2002", result)

    def test_student_suggested_twice_is_not_suggested(self):
        users = [{"badge": "1001", "name": "احمد محمد علي", "dept": "جم 1"},
                 {"badge": "1002", "name": "احمد محمد علي", "dept": "جم 1"}]
        self.assertEqual(zk_sync.suggest_matches(users, [{"id": 1, "name": "احمد محمد علي", "group_name": "الأولى"}]), {})

    def test_first_check_in_ignores_punches_after_cutoff(self):
        first = zk_sync.first_check_ins(punches(("1", "2026-10-20 08:20"), ("1", "2026-10-20 07:50"),
                                                ("2", "2026-10-20 14:05")), time(12, 0))
        self.assertEqual(first, {("1", date(2026, 10, 20)): time(7, 50)})

    def test_is_late_uses_grace(self):
        self.assertFalse(zk_sync.is_late(time(8, 15), time(8, 0), 15))
        self.assertTrue(zk_sync.is_late(time(8, 15, 1), time(8, 0), 15))

    def test_reader_rejects_non_mdb(self):
        with self.assertRaises(zk_sync.ZKReadError):
            zk_sync.validate_mdb_path(os.path.join(TEST_INSTANCE, "x.txt"))
        with self.assertRaises(zk_sync.ZKReadError):
            zk_sync.validate_mdb_path(os.path.join(TEST_INSTANCE, "missing.mdb"))


class ZkRoutesTest(unittest.TestCase):
    def setUp(self):
        import routes.auth
        routes.auth._failed_logins.clear()
        self.client = app.test_client()
        with app.app_context():
            db.create_all()
            college = College(name="كلية الاختبار")
            other = College(name="كلية أخرى")
            db.session.add_all([college, other])
            db.session.flush()
            admin = User(username="admin", email="a@test.com", role="college_admin",
                         password_changed=True, college_id=college.id)
            admin.set_password("admin")
            db.session.add(admin)
            s1 = Student(rank="عقيد", name="أحمد محمد علي حسن ابراهيم", country="مصر",
                         group_name="الأولى", college_id=college.id)
            s2 = Student(rank="عقيد", name="محمود سيد احمد", country="مصر",
                         group_name="الثانية", college_id=college.id)
            foreign = Student(rank="عقيد", name="طالب كلية أخرى", country="مصر",
                              group_name="الأولى", college_id=other.id)
            db.session.add_all([s1, s2, foreign])
            db.session.commit()
            self.s1, self.s2, self.foreign = s1.id, s2.id, foreign.id
        self.client.post("/login", data={"username": "admin", "password": "admin"})
        res = self.client.put("/api/zk/config", json={"mdb_path": MDB, "start_time": "08:00",
                                                      "grace_minutes": 15, "checkin_cutoff": "12:00"})
        self.assertEqual(res.status_code, 200, res.get_json())

    def tearDown(self):
        with app.app_context():
            db.session.remove()
            db.drop_all()

    def fake_read(self, rows):
        return mock.patch("zk_sync.read_zktime", return_value={
            "users": ZK_USERS, "schedules": [{"start": "08:00", "late_minutes": 15}], "punches": punches(*rows)})

    def link(self):
        res = self.client.put("/api/zk/mapping", json={"mappings": {"1001": self.s1, "2001": self.s2}})
        self.assertEqual(res.status_code, 200, res.get_json())

    def sync(self, apply, start="2026-10-20", end="2026-10-21"):
        return self.client.post("/api/zk/sync", json={"start": start, "end": end, "apply": apply})

    def records(self):
        with app.app_context():
            return {(a.student_id, a.date.isoformat()): (a.status, a.source) for a in Attendance.query.all()}

    def test_config_validation(self):
        self.assertEqual(self.client.put("/api/zk/config", json={"mdb_path": MDB, "start_time": "8h"}).status_code, 400)
        self.assertEqual(self.client.put("/api/zk/config", json={"mdb_path": MDB, "checkin_cutoff": "07:00"}).status_code, 400)
        self.assertEqual(self.client.put("/api/zk/config", json={"mdb_path": "C:/nope.mdb"}).status_code, 400)
        self.assertEqual(self.client.get("/api/zk/config").get_json()["start_time"], "08:00")

    def test_config_is_per_college(self):
        with app.app_context():
            keys = [s.key for s in Settings.query.all()]
        self.assertTrue(any(k.startswith("zk_sync:") for k in keys))

    def test_mapping_suggests_and_saves(self):
        with self.fake_read([]):
            data = self.client.get("/api/zk/mapping").get_json()
        by_badge = {u["badge"]: u for u in data["users"]}
        self.assertEqual(by_badge["1001"]["suggested_id"], self.s1)
        self.assertEqual(by_badge["2001"]["suggested_id"], self.s2)
        self.assertIsNone(by_badge["2002"]["suggested_id"])
        self.assertNotIn(self.foreign, [s["id"] for s in data["students"]])
        self.link()
        with self.fake_read([]):
            data = self.client.get("/api/zk/mapping").get_json()
        self.assertEqual({u["badge"]: u["student_id"] for u in data["users"]}["1001"], self.s1)

    def test_mapping_rejects_other_college_and_duplicates(self):
        res = self.client.put("/api/zk/mapping", json={"mappings": {"1001": self.foreign}})
        self.assertEqual(res.status_code, 404)
        res = self.client.put("/api/zk/mapping", json={"mappings": {"1001": self.s1, "2001": self.s1}})
        self.assertEqual(res.status_code, 400)

    def test_mapping_moves_badge_and_unlinks(self):
        self.link()
        self.client.put("/api/zk/mapping", json={"mappings": {"1001": self.s2}})
        with app.app_context():
            self.assertEqual(db.session.get(Student, self.s2).zk_badge, "1001")
            self.assertIsNone(db.session.get(Student, self.s1).zk_badge)
        self.client.put("/api/zk/mapping", json={"mappings": {"1001": None}})
        with app.app_context():
            self.assertIsNone(db.session.get(Student, self.s2).zk_badge)

    def test_preview_writes_nothing_and_apply_writes_late(self):
        self.link()
        rows = [("1001", "2026-10-20 08:40"), ("2001", "2026-10-20 07:30"), ("2001", "2026-10-20 14:01")]
        with self.fake_read(rows):
            preview = self.sync(False).get_json()
        self.assertFalse(preview["applied"])
        self.assertEqual(preview["totals"]["created"], 1)
        self.assertEqual(preview["days"][0]["late"][0]["time"], "08:40")
        self.assertEqual(preview["totals"]["days"], 1)  # 21/10 had no punches: not a working day
        self.assertEqual(self.records(), {})
        with self.fake_read(rows):
            self.assertTrue(self.sync(True).get_json()["applied"])
        self.assertEqual(self.records(), {(self.s1, "2026-10-20"): ("late", "zk")})
        self.assertIsNotNone(self.client.get("/api/zk/config").get_json()["last_sync"])

    def test_apply_only_chosen_days(self):
        self.link()
        rows = [("1001", "2026-10-20 08:40"), ("1001", "2026-10-21 09:40")]
        with self.fake_read(rows):
            result = self.client.post("/api/zk/sync", json={"start": "2026-10-20", "end": "2026-10-21",
                                                            "apply": True, "days": ["2026-10-21"]}).get_json()
        self.assertEqual(result["totals"]["days"], 1)
        self.assertEqual(self.records(), {(self.s1, "2026-10-21"): ("late", "zk")})
        res = self.client.post("/api/zk/sync", json={"start": "2026-10-20", "end": "2026-10-21", "days": "x"})
        self.assertEqual(res.status_code, 400)

    def test_manual_status_is_never_changed(self):
        self.link()
        self.client.post("/api/attendance", json={"student_id": self.s1, "date": "2026-10-20", "status": "medical"})
        with self.fake_read([("1001", "2026-10-20 09:30")]):
            result = self.sync(True).get_json()
        self.assertEqual(result["totals"]["kept_manual"], 1)
        self.assertEqual(self.records(), {(self.s1, "2026-10-20"): ("medical", None)})

    def test_manual_edit_of_synced_record_takes_over(self):
        self.link()
        with self.fake_read([("1001", "2026-10-20 09:30")]):
            self.sync(True)
        self.client.post("/api/attendance", json={"student_id": self.s1, "date": "2026-10-20", "status": "late"})
        # later the timetable changes so 09:30 is on time: the now-manual record stays
        self.client.put("/api/zk/config", json={"start_time": "09:30"})
        with self.fake_read([("1001", "2026-10-20 09:30")]):
            self.sync(True)
        self.assertEqual(self.records(), {(self.s1, "2026-10-20"): ("late", None)})

    def test_resync_removes_own_late_when_no_longer_late(self):
        self.link()
        with self.fake_read([("1001", "2026-10-20 08:30")]):
            self.sync(True)
        self.client.put("/api/zk/config", json={"grace_minutes": 45})
        with self.fake_read([("1001", "2026-10-20 08:30")]):
            result = self.sync(True).get_json()
        self.assertEqual(result["totals"]["removed"], 1)
        self.assertEqual(self.records(), {})

    def test_no_punch_is_reported_not_marked_absent(self):
        self.link()
        with self.fake_read([("1001", "2026-10-20 07:50"), ("2002", "2026-10-20 07:00")]):
            result = self.sync(True).get_json()
        self.assertEqual([p["name"] for p in result["days"][0]["no_punch"]], ["محمود سيد احمد"])
        self.assertEqual(result["unlinked_badges"], 1)
        self.assertEqual(self.records(), {})

    def test_sync_validates_dates_and_config(self):
        self.assertEqual(self.sync(False, start="2026-10-22", end="2026-10-01").status_code, 400)
        self.assertEqual(self.sync(False, start="x").status_code, 400)
        with mock.patch("zk_sync.read_zktime", side_effect=zk_sync.ZKReadError("تعذر")):
            res = self.sync(False)
        self.assertEqual(res.status_code, 400)
        self.assertEqual(res.get_json()["error"], "تعذر")

    def test_requires_college_admin(self):
        with app.app_context():
            user = User(username="viewer", email="v@test.com", role="user", password_changed=True,
                        college_id=College.query.first().id)
            user.set_password("viewer")
            db.session.add(user)
            db.session.commit()
        client = app.test_client()
        client.post("/login", data={"username": "viewer", "password": "viewer"})
        self.assertEqual(client.get("/api/zk/config").status_code, 403)
        self.assertEqual(client.post("/api/zk/sync", json={}).status_code, 403)

    def test_merge_keeps_badge(self):
        from routes.api import apply_duplicate_merges
        with app.app_context():
            college_id = db.session.get(Student, self.s1).college_id
            dup = Student(rank="عقيد", name="احمد محمد علي حسن ابراهيم", country="مصر", group_name="الأولى",
                          college_id=college_id, zk_badge="1001")
            db.session.add(dup)
            db.session.commit()
            apply_duplicate_merges([{"keep": {"id": self.s1}, "remove": [{"id": dup.id}]}])
            db.session.commit()
            self.assertEqual(db.session.get(Student, self.s1).zk_badge, "1001")


if __name__ == "__main__":
    unittest.main()
