import unittest
import json
import io
import openpyxl
from main import create_app
from models import db, Student, Settings, Attendance
from datetime import date

import tempfile

# In-memory database: tests must never touch instance/attendance.db
# (and a temporary instance folder for server_config.json / backup status)
TEST_INSTANCE = tempfile.mkdtemp(prefix="attendance-test-instance-")
import atexit, shutil
atexit.register(shutil.rmtree, TEST_INSTANCE, ignore_errors=True)
app = create_app({
    "TESTING": True,
    "SQLALCHEMY_DATABASE_URI": "sqlite:///:memory:",
    "SECRET_KEY": "test-secret-key",
    "INSTANCE_PATH": TEST_INSTANCE,
})

class AttendanceAppTestCase(unittest.TestCase):
    def setUp(self):
        import routes.auth
        routes.auth._failed_logins.clear()  # login throttling state is per process
        self.app = app.test_client()
        with app.app_context():
            db.create_all()
            from models import User
            from config import STATUSES_CONFIG
            # Add default statuses if not exists
            if not Settings.query.filter_by(key="statuses").first():
                settings = Settings(key="statuses", value=json.dumps(STATUSES_CONFIG))
                db.session.add(settings)
            # Test college: the admin and fixtures belong to it (data is isolated per college)
            from models import College
            college = College.query.filter_by(name="كلية الاختبار").first()
            if not college:
                college = College(name="كلية الاختبار")
                db.session.add(college)
                db.session.flush()
            self.college_id = college.id
            # Create or update default admin user for tests
            admin = User.query.filter_by(username="admin").first()
            if not admin:
                admin = User(username="admin", email="admin@test.com", role="college_admin", password_changed=True)
                db.session.add(admin)
            else:
                admin.password_changed = True
                admin.role = "college_admin"
            admin.college_id = college.id
            admin.set_password("admin")
            db.session.commit()
        # Authenticate client
        res = self.app.post('/login', data={'username': 'admin', 'password': 'admin'})
        if res.status_code not in (200, 302):
            raise RuntimeError(f"Test setup login failed with status code {res.status_code}")

    def tearDown(self):
        with app.app_context():
            db.session.remove()
            db.drop_all()

    def test_uses_in_memory_database(self):
        # Guard: tearDown runs drop_all(), so a real database file would be wiped
        with app.app_context():
            self.assertEqual(db.engine.url.database, ":memory:")

    def test_secret_key_is_random_and_persistent(self):
        import tempfile
        from main import load_or_create_secret_key
        with tempfile.TemporaryDirectory() as d1, tempfile.TemporaryDirectory() as d2:
            key1 = load_or_create_secret_key(d1)
            self.assertEqual(len(key1), 64)
            self.assertNotEqual(key1, "your-secret-key-change-this-in-production")
            # Same instance folder -> same key across restarts
            self.assertEqual(load_or_create_secret_key(d1), key1)
            # Different installation -> different key
            self.assertNotEqual(load_or_create_secret_key(d2), key1)

    def test_login_errors_render_form_not_415(self):
        client = app.test_client()
        res = client.post('/login', data={'username': 'admin', 'password': 'wrong'})
        self.assertEqual(res.status_code, 200)
        self.assertIn('Invalid username or password', res.data.decode('utf-8'))

        res = client.post('/login', data={'username': '', 'password': ''})
        self.assertEqual(res.status_code, 200)
        self.assertIn('Username and password required', res.data.decode('utf-8'))

        res = client.post('/login', json={'username': 'admin', 'password': 'wrong'})
        self.assertEqual(res.status_code, 401)
        res = client.post('/login', json={})
        self.assertEqual(res.status_code, 400)

    def test_login_next_redirect_only_local(self):
        for bad in ['https://evil.example', '//evil.example', '/\\evil.example']:
            client = app.test_client()
            res = client.post('/login?next=' + bad, data={'username': 'admin', 'password': 'admin'})
            self.assertEqual(res.status_code, 302)
            self.assertTrue(res.headers['Location'].endswith('/dashboard'), bad)

        client = app.test_client()
        res = client.post('/login?next=/api/students', data={'username': 'admin', 'password': 'admin'})
        self.assertTrue(res.headers['Location'].endswith('/api/students'))

    def _attendance_workbook(self, statuses, leading_blank_rows=0):
        wb = openpyxl.Workbook()
        ws = wb.active
        for _ in range(leading_blank_rows):
            ws.append([None])
        ws.append(["الرتبة", "الاسم", "الدولة", "الجماعة", "الاثنين\n20/7", "الثلاثاء\n21/7"])
        ws.append(["مقدم", "أحمد علي", "مصر", "الأولى"] + statuses)
        buf = io.BytesIO()
        wb.save(buf)
        buf.seek(0)
        return buf

    def _import(self, buf, year=None):
        data = {'file': (buf, 'att.xlsx')}
        if year is not None:
            data['year'] = str(year)
        return self.app.post('/api/import-excel', data=data, content_type='multipart/form-data')

    def test_import_excel_uses_given_year(self):
        res = self._import(self._attendance_workbook(["غائب", "تأخير"]), year=2026)
        self.assertEqual(res.status_code, 200, res.data)
        with app.app_context():
            dates = sorted((a.date, a.status) for a in Attendance.query.all())
        self.assertEqual(dates, [(date(2026, 7, 20), "absent"), (date(2026, 7, 21), "late")])

    def test_import_excel_defaults_to_current_year(self):
        res = self._import(self._attendance_workbook(["غائب", ""]))
        self.assertEqual(res.status_code, 200, res.data)
        with app.app_context():
            self.assertEqual([a.date for a in Attendance.query.all()], [date(date.today().year, 7, 20)])

    def test_import_excel_rejects_bad_year(self):
        for bad in ["1900", "abc", "99999"]:
            res = self._import(self._attendance_workbook(["غائب", ""]), year=bad)
            self.assertEqual(res.status_code, 400, bad)

    def test_import_excel_reimport_updates_instead_of_failing(self):
        self.assertEqual(self._import(self._attendance_workbook(["غائب", "تأخير"]), year=2026).status_code, 200)
        res = self._import(self._attendance_workbook(["عيادة", "تأخير"]), year=2026)
        self.assertEqual(res.status_code, 200, res.data)
        body = json.loads(res.data)
        self.assertEqual((body["attendance_added"], body["attendance_updated"]), (0, 1))
        with app.app_context():
            self.assertEqual(Student.query.count(), 1)
            self.assertEqual(sorted((a.date.day, a.status) for a in Attendance.query.all()),
                             [(20, "medical"), (21, "late")])

    def test_import_excel_header_not_on_first_row(self):
        res = self._import(self._attendance_workbook(["غائب", ""], leading_blank_rows=2), year=2026)
        self.assertEqual(res.status_code, 200, res.data)
        with app.app_context():
            # The header row itself must not be imported as a student
            self.assertEqual([s.name for s in Student.query.all()], ["أحمد علي"])

    def _academy_client(self):
        """Client logged in as an academy admin (no college)."""
        from models import User
        with app.app_context():
            if not User.query.filter_by(username="academy_admin").first():
                u = User(username="academy_admin", email="academy@test.com", role="academy_admin",
                         password_changed=True)
                u.set_password("academy_pw")
                db.session.add(u)
                db.session.commit()
        c = app.test_client()
        c.post('/login', data={'username': 'academy_admin', 'password': 'academy_pw'})
        return c

    def test_settings_rejects_invalid_statuses(self):
        good = {"ar": "حالة", "color": "#112233", "weight": 1}
        bad_payloads = [
            None, [], "x", {},                                   # body / statuses not an object
            {"statuses": None}, {"statuses": []}, {"statuses": {}},
            {"statuses": {"a": dict(good, ar="")}},             # empty Arabic name
            {"statuses": {"a": dict(good, color="red")}},       # not #RRGGBB
            {"statuses": {"a": dict(good, color="#12")}},
            {"statuses": {"a": dict(good, weight=-1)}},         # negative weight
            {"statuses": {"a": dict(good, weight="2")}},        # weight as string
            {"statuses": {"a": "not-a-dict"}},
            {"statuses": {"x" * 21: good}},                     # longer than the DB column
        ]
        academy = self._academy_client()
        for payload in bad_payloads:
            res = academy.post('/api/settings', data=json.dumps(payload), content_type='application/json')
            self.assertEqual(res.status_code, 400, payload)
        with app.app_context():
            stored = json.loads(Settings.query.filter_by(key="statuses").first().value)
        self.assertIn("present", stored)  # nothing was overwritten

    def test_settings_accepts_real_custom_statuses(self):
        # Copy of the statuses currently saved in the production database
        real = {
            "absent": {"ar": "غائب", "color": "#ef4444", "en": "Absent", "weight": 4},
            "duty": {"ar": "مأمورية", "color": "#c69fad", "weight": 0},
            "excused": {"ar": "عارضة", "color": "#f59e0b", "en": "Excused", "weight": 2},
            "hosptal": {"ar": "حجز بالمست", "color": "#00fbff", "weight": 1},
            "late": {"ar": "تأخير بدون إذن", "color": "#f99a9a", "en": "Late", "weight": 0.5},
            "late_2": {"ar": "تأخير 2 محاضرة", "color": "#e0f63c", "weight": 1},
            "late_3": {"ar": "تأخير 3 محاضرة", "color": "#3b82f6", "weight": 1.5},
            "late_4": {"ar": "تأخير 4 محاضرة", "color": "#a9c8f9", "weight": 2},
            "late_5": {"ar": "تأخير 5 محاضرة", "color": "#f63cb2", "weight": 2.5},
            "medical": {"ar": "عيادة", "color": "#3b82f6", "en": "Medical", "weight": 1},
            "present": {"ar": "حاضر", "color": "#22c55e", "en": "Present", "weight": 0},
            "x": {"ar": "أذن 1", "color": "#c5ecca", "weight": 0.25},
            "x2": {"ar": "أذن 2", "color": "#62ea84", "weight": 0.5},
            "x3": {"ar": "أذن 3", "color": "#00787a", "weight": 0.75},
        }
        res = self._academy_client().post('/api/settings', json={"statuses": real})
        self.assertEqual(res.status_code, 200, res.data)

        # Custom statuses are then valid for attendance
        with app.app_context():
            s = Student(college_id=self.college_id, rank="r", name="n", country="c", group_name="g")
            db.session.add(s)
            db.session.commit()
            s_id = s.id
        res = self.app.post('/api/attendance', json={"student_id": s_id, "date": "2026-07-20", "status": "late_2"})
        self.assertEqual(res.status_code, 201, res.data)

    def test_attendance_rejects_unknown_status_and_student(self):
        with app.app_context():
            s = Student(college_id=self.college_id, rank="r", name="n", country="c", group_name="g")
            db.session.add(s)
            db.session.commit()
            s_id = s.id
        cases = [
            ({"student_id": s_id, "date": "2026-07-20", "status": "xyz"}, 400),
            ({"student_id": 99999, "date": "2026-07-20", "status": "absent"}, 404),
            ({"student_id": "1", "date": "2026-07-20", "status": "absent"}, 404),
            ({"student_id": s_id, "date": "20-07-2026", "status": "absent"}, 400),
            ({"student_id": s_id, "status": "absent"}, 400),
        ]
        for payload, expected in cases:
            res = self.app.post('/api/attendance', json=payload)
            self.assertEqual(res.status_code, expected, payload)
        res = self.app.post('/api/attendance', data="not json", content_type='text/plain')
        self.assertEqual(res.status_code, 400)
        with app.app_context():
            self.assertEqual(Attendance.query.count(), 0)

    def test_add_student_rejects_blank_fields_and_trims(self):
        for blank in ["", "   ", None]:
            res = self.app.post('/api/students', json={"rank": "r", "name": blank, "country": "c", "group_name": "g"})
            self.assertEqual(res.status_code, 400, repr(blank))
        res = self.app.post('/api/students', json={"rank": " مقدم ", "name": "  أحمد  ", "country": "مصر", "group_name": " الأولى "})
        self.assertEqual(res.status_code, 201)
        with app.app_context():
            s = Student.query.one()
            self.assertEqual((s.rank, s.name, s.group_name), ("مقدم", "أحمد", "الأولى"))

    def test_manual_deduction_validation(self):
        with app.app_context():
            s = Student(college_id=self.college_id, rank="r", name="n", country="c", group_name="g")
            db.session.add(s)
            db.session.commit()
            s_id = s.id
        url = f'/api/students/{s_id}/manual-deduction'
        for bad in ["abc", -1, None, True, [], "nan"]:
            res = self.app.patch(url, json={"manual_deduction": bad})
            self.assertEqual(res.status_code, 400, repr(bad))
        self.assertEqual(self.app.patch(url, json={}).status_code, 400)
        self.assertEqual(self.app.patch(url, data="x", content_type='text/plain').status_code, 400)
        self.assertEqual(self.app.put(f'/api/students/{s_id}', json={"manual_deduction": -3}).status_code, 400)
        res = self.app.patch(url, json={"manual_deduction": "2.5"})
        self.assertEqual(res.status_code, 200)
        with app.app_context():
            self.assertEqual(db.session.get(Student, s_id).manual_deduction, 2.5)

    def _make_duplicate_pair(self):
        """Mirror the production pattern: old record with attendance + real group,
        newer record from the bio import with bio data and the default group."""
        with app.app_context():
            old = Student(college_id=self.college_id, rank="عقيد أح", name="أسامة عبد الرحيم صبري", country="المشاه", group_name="السابعة")
            db.session.add(old)
            db.session.flush()
            db.session.add_all([
                Attendance(student_id=old.id, date=date(2026, 7, 20), status="late"),
                Attendance(student_id=old.id, date=date(2026, 7, 21), status="absent"),
            ])
            new = Student(college_id=self.college_id, rank="عقيد أح", name="اسامه عبد الرحيم صبرى", country="المشاه", group_name="الأولى",
                          bio_data=json.dumps({"الهاتف": "0100"}, ensure_ascii=False))
            other = Student(college_id=self.college_id, rank="r", name="شخص آخر", country="c", group_name="الثانية")
            db.session.add_all([new, other])
            db.session.commit()
            return old.id, new.id

    def test_merge_duplicates_preview_does_not_change_anything(self):
        old_id, new_id = self._make_duplicate_pair()
        for body in [{}, {"apply": "yes"}, {"apply": 1}]:
            res = self.app.post('/api/students/merge-duplicates', json=body)
            self.assertEqual(res.status_code, 200)
            plan = json.loads(res.data)
            self.assertFalse(plan["applied"])
            self.assertEqual(len(plan["merges"]), 1)
            self.assertEqual(plan["merges"][0]["keep"]["id"], old_id)
            self.assertEqual([r["id"] for r in plan["merges"][0]["remove"]], [new_id])
        with app.app_context():
            self.assertEqual(Student.query.count(), 3)

    def test_merge_duplicates_keeps_attendance_group_and_bio(self):
        old_id, new_id = self._make_duplicate_pair()
        res = self.app.post('/api/students/merge-duplicates', json={"apply": True})
        self.assertEqual(res.status_code, 200, res.data)
        self.assertEqual(json.loads(res.data)["removed_students"], 1)
        with app.app_context():
            self.assertEqual(Student.query.count(), 2)
            self.assertIsNone(db.session.get(Student, new_id))
            kept = db.session.get(Student, old_id)
            self.assertEqual(kept.group_name, "السابعة")          # real group kept, not the import default
            self.assertEqual(json.loads(kept.bio_data), {"الهاتف": "0100"})
            self.assertEqual(sorted(a.status for a in kept.attendances), ["absent", "late"])
            self.assertEqual(Attendance.query.count(), 2)          # no attendance lost

    def test_merge_duplicates_moves_attendance_from_removed_record(self):
        with app.app_context():
            a = Student(college_id=self.college_id, rank="r", name="محمد علي", country="c", group_name="الثانية")
            b = Student(college_id=self.college_id, rank="r", name="محمد على", country="c", group_name="الأولى")
            db.session.add_all([a, b])
            db.session.flush()
            db.session.add(Attendance(student_id=b.id, date=date(2026, 7, 22), status="medical"))
            db.session.commit()
            b_id = b.id
        res = self.app.post('/api/students/merge-duplicates', json={"apply": True})
        self.assertEqual(res.status_code, 200, res.data)
        with app.app_context():
            self.assertEqual(Student.query.count(), 1)
            kept = Student.query.one()
            self.assertEqual(kept.id, b_id)  # the record with attendance is the one kept
            self.assertEqual([a.status for a in kept.attendances], ["medical"])

    def test_merge_duplicates_skips_likely_different_people(self):
        with app.app_context():
            a = Student(college_id=self.college_id, rank="r", name="أحمد محمود", country="c", group_name="الثانية")
            b = Student(college_id=self.college_id, rank="r", name="احمد محمود", country="c", group_name="الثالثة")
            db.session.add_all([a, b])
            db.session.flush()
            db.session.add_all([Attendance(student_id=a.id, date=date(2026, 7, 20), status="late"),
                                Attendance(student_id=b.id, date=date(2026, 7, 20), status="absent")])
            db.session.commit()
        res = self.app.post('/api/students/merge-duplicates', json={"apply": True})
        plan = json.loads(res.data)
        self.assertEqual(plan["merges"], [])
        self.assertEqual(len(plan["skipped"]), 1)
        with app.app_context():
            self.assertEqual(Student.query.count(), 2)
            self.assertEqual(Attendance.query.count(), 2)

    def test_upload_size_limit(self):
        self.assertEqual(app.config["MAX_CONTENT_LENGTH"], 10 * 1024 * 1024)
        big = io.BytesIO(b"0" * (10 * 1024 * 1024 + 1))
        res = self.app.post('/api/import-excel', data={'file': (big, 'big.xlsx'), 'year': '2026'},
                            content_type='multipart/form-data')
        self.assertEqual(res.status_code, 413)
        self.assertIn('الحد الأقصى', json.loads(res.data)['error'])

    def test_photo_size_limit(self):
        import base64
        with app.app_context():
            s = Student(college_id=self.college_id, rank="r", name="n", country="c", group_name="g")
            db.session.add(s)
            db.session.commit()
            s_id = s.id
        too_big = b"\xff" * (2 * 1024 * 1024 + 3)
        uri = "data:image/jpeg;base64," + base64.b64encode(too_big).decode()
        self.assertEqual(self.app.put(f'/api/students/{s_id}', json={"photo": uri}).status_code, 400)
        res = self.app.post(f'/api/students/{s_id}/photo',
                            data={'file': (io.BytesIO(too_big), 'p.jpg', 'image/jpeg')},
                            content_type='multipart/form-data')
        self.assertEqual(res.status_code, 400)
        ok = "data:image/jpeg;base64," + base64.b64encode(b"\xff" * 100 * 1024).decode()
        self.assertEqual(self.app.put(f'/api/students/{s_id}', json={"photo": ok}).status_code, 200)

    def test_imports_accept_only_xlsx(self):
        for url in ['/api/import-excel', '/api/students/import-bio']:
            for name in ['old.xls', 'data.csv', 'noext']:
                res = self.app.post(url, data={'file': (io.BytesIO(b"x"), name), 'year': '2026'},
                                    content_type='multipart/form-data')
                self.assertEqual(res.status_code, 400, (url, name))
                self.assertIn('.xlsx', json.loads(res.data)['error'])
        # Upper-case extension is still a valid xlsx
        res = self._import_named(self._attendance_workbook(["غائب", ""]), 'ATT.XLSX')
        self.assertEqual(res.status_code, 200, res.data)

    def _import_named(self, buf, filename):
        return self.app.post('/api/import-excel', data={'file': (buf, filename), 'year': '2026'},
                             content_type='multipart/form-data')

    # --- Multi-college stage 1.1: College model and migration of existing data ---

    def _old_schema_db(self, path):
        """Create a database shaped like the pre-college versions, with sample data."""
        import sqlite3
        c = sqlite3.connect(path)
        c.executescript("""
            CREATE TABLE user (id INTEGER PRIMARY KEY, username VARCHAR(80) UNIQUE NOT NULL,
                password_hash VARCHAR(255) NOT NULL, email VARCHAR(120) UNIQUE NOT NULL,
                role VARCHAR(20), password_changed BOOLEAN DEFAULT 0, created_at DATETIME);
            CREATE TABLE settings (id INTEGER PRIMARY KEY, key VARCHAR(50) UNIQUE NOT NULL, value TEXT NOT NULL);
            CREATE TABLE student (id INTEGER PRIMARY KEY, rank VARCHAR(50) NOT NULL, name VARCHAR(100) NOT NULL,
                country VARCHAR(50) NOT NULL, group_name VARCHAR(50) NOT NULL, manual_deduction FLOAT DEFAULT 0.0,
                bio_data TEXT, photo TEXT, created_at DATETIME);
            CREATE TABLE attendance (id INTEGER PRIMARY KEY, student_id INTEGER NOT NULL REFERENCES student(id),
                date DATE NOT NULL, status VARCHAR(20) NOT NULL,
                CONSTRAINT unique_attendance UNIQUE (student_id, date));
            INSERT INTO user (username, password_hash, email, role, password_changed)
                VALUES ('admin', 'x', 'admin@x', 'admin', 1), ('u1', 'x', 'u1@x', 'user', 1);
            INSERT INTO student (rank, name, country, group_name) VALUES
                ('r', 'دارس أول', 'c', 'الأولى'), ('r', 'دارس ثان', 'c', 'الثانية');
            INSERT INTO attendance (student_id, date, status) VALUES (1, '2026-07-20', 'late'), (2, '2026-07-21', 'absent');
        """)
        c.commit()
        c.close()

    def _app_on_file(self, path):
        from main import create_app as make_app
        return make_app({"SQLALCHEMY_DATABASE_URI": f"sqlite:///{path}", "SECRET_KEY": "k"})

    def test_college_migration_from_old_database(self):
        import tempfile, os, sqlite3
        from main import init_db
        from models import College, User
        with tempfile.TemporaryDirectory() as d:
            path = os.path.join(d, "old.db")
            self._old_schema_db(path)
            file_app = self._app_on_file(path)
            init_db(file_app)
            with file_app.app_context():
                colleges = College.query.all()
                self.assertEqual([c.name for c in colleges], ["كلية الحرب العليا"])
                cid = colleges[0].id
                self.assertEqual(colleges[0].header_line, "الأكاديمية العسكرية للدراسات العليا والإستراتيجية")
                self.assertEqual({s.college_id for s in Student.query.all()}, {cid})
                self.assertEqual({u.college_id for u in User.query.all()}, {cid})
                # the old single-college "admin" role becomes the college admin role
                self.assertEqual({u.username: u.role for u in User.query.all()},
                                 {"admin": "college_admin", "u1": "user"})
                self.assertEqual(Student.query.count(), 2)
                self.assertEqual(sorted((a.student_id, a.status) for a in Attendance.query.all()),
                                 [(1, "late"), (2, "absent")])
                # A later academy-level account (no college) must not be reassigned on restart
                db.session.add(User(username="academy", email="ac@x", password_hash="x", role="user"))
                db.session.commit()
            init_db(file_app)  # second start
            with file_app.app_context():
                self.assertEqual(College.query.count(), 1)
                self.assertIsNone(User.query.filter_by(username="academy").one().college_id)
            with file_app.app_context():
                db.session.remove()
                db.engine.dispose()  # release the file before the temp dir is removed

    def test_college_created_on_fresh_install(self):
        import tempfile, os
        from main import init_db
        from models import College, User
        with tempfile.TemporaryDirectory() as d:
            file_app = self._app_on_file(os.path.join(d, "new.db"))
            init_db(file_app)
            with file_app.app_context():
                college = College.query.one()
                self.assertEqual(college.name, "كلية الحرب العليا")
                self.assertEqual(User.query.filter_by(username="admin").one().college_id, college.id)
                db.session.remove()
                db.engine.dispose()

    def test_new_students_get_creators_college(self):
        from models import College, User
        with app.app_context():
            college = College(name="كلية الدفاع الوطني")
            db.session.add(college)
            db.session.flush()
            User.query.filter_by(username="admin").one().college_id = college.id
            db.session.commit()
            cid = college.id
        # manual add
        self.assertEqual(self.app.post('/api/students', json={"rank": "r", "name": "يدوي", "country": "c",
                                                              "group_name": "g"}).status_code, 201)
        # attendance Excel import
        self.assertEqual(self._import(self._attendance_workbook(["غائب", ""]), year=2026).status_code, 200)
        # bio import (new name -> new student)
        wb = openpyxl.Workbook()
        wb.active.append(["الاسم", "الهاتف"])
        wb.active.append(["دارس من البيانات الشاملة", "000"])
        buf = io.BytesIO(); wb.save(buf); buf.seek(0)
        res = self.app.post('/api/students/import-bio', data={'file': (buf, 'bio.xlsx')},
                            content_type='multipart/form-data')
        self.assertEqual(res.status_code, 200, res.data)
        with app.app_context():
            self.assertEqual(Student.query.count(), 3)
            self.assertEqual({s.college_id for s in Student.query.all()}, {cid})

    # --- Multi-college stage 1.2: data isolation between colleges ---

    def _setup_two_colleges(self):
        """College A = the test college (self.app's admin). College B gets its own admin
        and one student with the same name as A's student."""
        from models import College, User
        with app.app_context():
            a = Student(college_id=self.college_id, rank="عقيد", name="أحمد سامي فوزي", country="مصر",
                        group_name="الأولى", manual_deduction=1.5,
                        bio_data=json.dumps({"سري_أ": "قيمة أ"}, ensure_ascii=False))
            db.session.add(a)
            db.session.flush()
            db.session.add_all([Attendance(student_id=a.id, date=date(2026, 7, 20), status="late"),
                                Attendance(student_id=a.id, date=date(2026, 7, 21), status="absent")])
            college_b = College(name="كلية ب")
            db.session.add(college_b)
            db.session.flush()
            b = Student(college_id=college_b.id, rank="عقيد", name="احمد سامى فوزى", country="مصر",
                        group_name="الأولى")
            admin_b = User(username="admin_b", email="b@test.com", role="college_admin", password_changed=True,
                           college_id=college_b.id)
            admin_b.set_password("admin_b_pw")
            db.session.add_all([b, admin_b])
            db.session.commit()
            ids = (a.id, b.id, college_b.id)
        client_b = app.test_client()
        client_b.post('/login', data={'username': 'admin_b', 'password': 'admin_b_pw'})
        return ids, client_b

    def _college_a_snapshot(self):
        with app.app_context():
            students = [(s.id, s.rank, s.name, s.country, s.group_name, s.manual_deduction, s.bio_data, s.photo)
                        for s in Student.query.filter_by(college_id=self.college_id).order_by(Student.id)]
            ids = [s[0] for s in students]
            att = sorted((x.student_id, x.date, x.status) for x in Attendance.query.filter(Attendance.student_id.in_(ids)))
            return students, att

    def test_college_isolation_reads(self):
        (a_id, b_id, _), b = self._setup_two_colleges()
        names = [s["name"] for s in b.get('/api/students').get_json()]
        self.assertEqual(names, ["احمد سامى فوزى"])
        self.assertEqual(b.get('/api/attendance?date=2026-07-20').get_json(), [])
        self.assertEqual(b.get('/api/attendance').get_json(), [])
        self.assertEqual(b.get('/api/attendance/range?start=2026-07-01&end=2026-07-31').get_json(), [])
        self.assertNotIn("سري_أ", b.get('/api/students/bio-columns').get_json())
        res = b.post('/api/export', json={"start_date": "2026-07-19", "end_date": "2026-07-22"})
        self.assertEqual(res.status_code, 200)
        ws = openpyxl.load_workbook(io.BytesIO(res.data)).active
        exported = [row[1] for row in ws.iter_rows(min_row=2, values_only=True)]
        self.assertEqual(exported, ["احمد سامى فوزى"])
        # College A's admin still sees only A
        self.assertEqual([s["id"] for s in self.app.get('/api/students').get_json()], [a_id])

    def test_college_isolation_writes_cannot_touch_other_college(self):
        (a_id, b_id, _), b = self._setup_two_colleges()
        before = self._college_a_snapshot()
        photo = "data:image/png;base64,iVBORw0KGgo="
        # Direct access by id -> 404 (indistinguishable from a missing student)
        self.assertEqual(b.put(f'/api/students/{a_id}', json={"name": "x"}).status_code, 404)
        self.assertEqual(b.post(f'/api/students/{a_id}', json={"name": "x"}).status_code, 404)
        self.assertEqual(b.post(f'/api/students/{a_id}/photo', json={"photo": photo}).status_code, 404)
        self.assertEqual(b.delete(f'/api/students/{a_id}/photo').status_code, 404)
        self.assertEqual(b.patch(f'/api/students/{a_id}/manual-deduction', json={"manual_deduction": 9}).status_code, 404)
        self.assertEqual(b.post('/api/attendance', json={"student_id": a_id, "date": "2026-07-22", "status": "absent"}).status_code, 404)
        self.assertEqual(b.delete(f'/api/students/{a_id}').status_code, 404)
        # Bulk operations silently skip other colleges' records
        self.assertEqual(b.post('/api/students/bulk-delete', json={"student_ids": [a_id]}).get_json()["deleted_count"], 0)
        self.assertEqual(b.post('/api/students/clear-bio', json={"student_ids": [a_id]}).get_json()["cleared_count"], 0)
        # Group operations use B's students only (B has a student in "الأولى" too)
        self.assertEqual(b.post('/api/students/clear-bio', json={"group_name": "الأولى"}).get_json()["cleared_count"], 1)
        # Merge: same name in two colleges are two people
        self.assertEqual(b.post('/api/students/merge-duplicates', json={"apply": True}).get_json()["merged_groups"], 0)
        # Imports: A's name in B's file creates/updates B's data only
        wb = openpyxl.Workbook()
        wb.active.append(["الرتبة", "الاسم", "الدولة", "الجماعة", "الاثنين\n20/7"])
        wb.active.append(["عقيد", "أحمد سامي فوزي", "مصر", "الأولى", "عيادة"])
        buf = io.BytesIO(); wb.save(buf); buf.seek(0)
        self.assertEqual(b.post('/api/import-excel', data={'file': (buf, 'a.xlsx'), 'year': '2026'},
                                content_type='multipart/form-data').status_code, 200)
        wb = openpyxl.Workbook()
        wb.active.append(["الاسم", "الهاتف"])
        wb.active.append(["أحمد سامي فوزي", "999"])
        buf = io.BytesIO(); wb.save(buf); buf.seek(0)
        self.assertEqual(b.post('/api/students/import-bio', data={'file': (buf, 'b.xlsx')},
                                content_type='multipart/form-data').status_code, 200)
        # Delete group / clear all: only B
        b.post('/api/students/delete-group', json={"group_name": "الأولى"})
        self.assertEqual(b.post('/api/students/clear-all').status_code, 200)
        self.assertEqual(b.get('/api/students').get_json(), [])
        # College A is exactly as before
        self.assertEqual(self._college_a_snapshot(), before)

    def test_account_without_college_sees_nothing(self):
        from models import User
        self._setup_two_colleges()
        with app.app_context():
            u = User(username="academy_view", email="av@test.com", role="user", password_changed=True)
            u.set_password("academy_pw")
            db.session.add(u)
            db.session.commit()
        c = app.test_client()
        c.post('/login', data={'username': 'academy_view', 'password': 'academy_pw'})
        self.assertEqual(c.get('/api/students').get_json(), [])
        self.assertEqual(c.get('/api/attendance').get_json(), [])

    # --- Multi-college stage 2.1: roles and permissions ---

    def _user_client(self):
        """Client logged in as a regular user of the test college."""
        from models import User
        with app.app_context():
            u = User(college_id=self.college_id, username="plain_user", email="plain_user@test.com",
                     role="user", password_changed=True)
            u.set_password("plain_pw")
            db.session.add(u)
            db.session.commit()
        c = app.test_client()
        c.post('/login', data={'username': 'plain_user', 'password': 'plain_pw'})
        return c

    def _student_writes(self, client, s_id):
        """Status codes of every student/attendance write endpoint."""
        xlsx = lambda: (self._attendance_workbook(["غائب", ""]), 'a.xlsx')
        return {
            "add": client.post('/api/students', json={"rank": "r", "name": "n", "country": "c", "group_name": "g"}).status_code,
            "edit": client.put(f'/api/students/{s_id}', json={"name": "x"}).status_code,
            "photo": client.post(f'/api/students/{s_id}/photo', json={"photo": None}).status_code,
            "del_photo": client.delete(f'/api/students/{s_id}/photo').status_code,
            "deduction": client.patch(f'/api/students/{s_id}/manual-deduction', json={"manual_deduction": 1}).status_code,
            "attendance": client.post('/api/attendance', json={"student_id": s_id, "date": "2026-07-20", "status": "late"}).status_code,
            "import": client.post('/api/import-excel', data={'file': xlsx(), 'year': '2026'}, content_type='multipart/form-data').status_code,
            "import_bio": client.post('/api/students/import-bio', data={'file': xlsx()}, content_type='multipart/form-data').status_code,
            "merge": client.post('/api/students/merge-duplicates', json={}).status_code,
            "clear_bio": client.post('/api/students/clear-bio', json={"student_ids": [s_id]}).status_code,
            "bulk_delete": client.post('/api/students/bulk-delete', json={"student_ids": [-1]}).status_code,
            "delete_group": client.post('/api/students/delete-group', json={"group_name": "nope"}).status_code,
            "delete": client.delete(f'/api/students/{s_id}').status_code,
            "clear_all": client.post('/api/students/clear-all').status_code,
        }

    def _one_student(self):
        with app.app_context():
            s = Student(college_id=self.college_id, rank="r", name="دارس الصلاحيات", country="c", group_name="g")
            db.session.add(s)
            db.session.commit()
            return s.id

    def test_academy_admin_cannot_edit_students_or_attendance(self):
        s_id = self._one_student()
        codes = self._student_writes(self._academy_client(), s_id)
        self.assertEqual(set(codes.values()), {403}, codes)
        with app.app_context():
            self.assertEqual(db.session.get(Student, s_id).name, "دارس الصلاحيات")
            self.assertEqual(Attendance.query.count(), 0)

    def test_regular_user_cannot_edit(self):
        s_id = self._one_student()
        c = self._user_client()
        codes = self._student_writes(c, s_id)
        self.assertEqual(set(codes.values()), {403}, codes)
        self.assertEqual(c.post('/api/settings', json={"statuses": {}}).status_code, 403)
        self.assertEqual(len(c.get('/api/students').get_json()), 1)  # but can read own college

    def test_college_admin_cannot_change_statuses_or_stop_server(self):
        from unittest import mock
        statuses = {"present": {"ar": "حاضر", "color": "#22c55e", "weight": 0}}
        with mock.patch("routes.api.Timer") as timer:
            self.assertEqual(self.app.post('/api/settings', json={"statuses": statuses}).status_code, 403)
            self.assertEqual(self.app.post('/api/shutdown').status_code, 403)
            timer.assert_not_called()
        # college admin still edits students of their college
        s_id = self._one_student()
        self.assertEqual(self.app.put(f'/api/students/{s_id}', json={"name": "تعديل"}).status_code, 200)

    def test_academy_admin_manages_statuses_and_server(self):
        from unittest import mock
        academy = self._academy_client()
        statuses = {"present": {"ar": "حاضر", "color": "#22c55e", "weight": 0}}
        self.assertEqual(academy.post('/api/settings', json={"statuses": statuses}).status_code, 200)
        with mock.patch("routes.api.Timer") as timer:  # do not really exit the test process
            self.assertEqual(academy.post('/api/shutdown').status_code, 200)
            timer.assert_called_once()
        self.assertEqual(academy.get('/api/students').get_json(), [])  # no college data (read-only view: stage 3)

    def test_register_by_role(self):
        from models import User, College
        with app.app_context():
            other = College(name="كلية أخرى")
            db.session.add(other)
            db.session.commit()
            other_id = other.id
        form = lambda name, **extra: dict({'username': name, 'email': f'{name}@t.com', 'password': 'secret1',
                                           'password_confirm': 'secret1'}, **extra)
        # college admin: always a regular user of their own college, whatever is posted
        self.assertEqual(self.app.post('/register', data=form("by_college", role="college_admin",
                                                               college_id=str(other_id))).status_code, 200)
        # academy admin: chooses role and college
        academy = self._academy_client()
        self.assertEqual(academy.post('/register', data=form("new_head", role="college_admin",
                                                               college_id=str(other_id))).status_code, 200)
        self.assertEqual(academy.post('/register', data=form("bad_role", role="academy_admin",
                                                               college_id=str(other_id))).status_code, 200)
        self.assertEqual(academy.post('/register', data=form("bad_college", role="user",
                                                               college_id="99999")).status_code, 200)
        page = academy.get('/register').data.decode('utf-8')
        self.assertIn('name="college_id"', page)
        self.assertIn('كلية أخرى', page)
        self.assertNotIn('name="college_id"', self.app.get('/register').data.decode('utf-8'))
        # regular user: cannot create accounts
        self.assertEqual(self._user_client().post('/register', data=form("by_user")).status_code, 302)
        with app.app_context():
            accounts = {u.username: (u.role, u.college_id) for u in User.query.all()}
        self.assertEqual(accounts["by_college"], ("user", self.college_id))
        self.assertEqual(accounts["new_head"], ("college_admin", other_id))
        for rejected in ("bad_role", "bad_college", "by_user"):
            self.assertNotIn(rejected, accounts)

    def test_dashboard_buttons_by_role(self):
        college = self.app.get('/dashboard').data.decode('utf-8')
        self.assertIn('/logout', college)
        self.assertNotIn('إيقاف الخادم', college)
        self.assertIn('id="btnPreviewMerge"', college)
        self.assertNotIn('id="addStatusForm"', college)
        # the academy works from its own page (stage 2.2)
        academy = self._academy_client().get('/academy').data.decode('utf-8')
        self.assertIn('إيقاف الخادم', academy)
        self.assertIn('id="addStatusForm"', academy)
        user = self._user_client().get('/dashboard').data.decode('utf-8')
        self.assertNotIn('إيقاف الخادم', user)
        self.assertNotIn('showSettingsModal()" class', user)

    def test_create_academy_admin_script(self):
        import tempfile, os, subprocess, sys
        from main import init_db
        from models import User
        root = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
        with tempfile.TemporaryDirectory() as d:
            path = os.path.join(d, "srv.db")
            file_app = self._app_on_file(path)
            init_db(file_app)
            with file_app.app_context():
                db.session.remove(); db.engine.dispose()
            run = lambda *a: subprocess.run([sys.executable, os.path.join(root, "scripts", "create_academy_admin.py"), *a],
                                            capture_output=True, text=True)
            self.assertNotEqual(run("academy", "--db", path, "--password", "abc").returncode, 0)  # too short
            res = run("academy", "--db", path, "--password", "academy-pw-1")
            self.assertEqual(res.returncode, 0, res.stderr)
            self.assertNotIn("academy-pw-1", res.stdout + res.stderr)
            self.assertNotEqual(run("academy", "--db", path, "--password", "academy-pw-1").returncode, 0)  # exists
            with file_app.app_context():
                u = User.query.filter_by(username="academy").one()
                self.assertEqual((u.role, u.college_id, u.password_changed), ("academy_admin", None, False))
                db.session.remove(); db.engine.dispose()
            file_app.config["TESTING"] = True
            c = file_app.test_client()
            res = c.post('/login', data={'username': 'academy', 'password': 'academy-pw-1'})
            self.assertTrue(res.headers['Location'].endswith('/force-password-change'))
            with file_app.app_context():
                db.session.remove(); db.engine.dispose()

    # --- Multi-college stage 2.2: academy management page ---

    def test_academy_page_access(self):
        academy = self._academy_client()
        self.assertEqual(academy.get('/academy').status_code, 200)
        # academy accounts are sent to their page instead of the college dashboard
        res = academy.get('/dashboard')
        self.assertEqual(res.status_code, 302)
        self.assertTrue(res.headers['Location'].endswith('/academy'))
        # college admins / users / visitors cannot open it
        res = self.app.get('/academy')
        self.assertTrue(res.headers['Location'].endswith('/dashboard'))
        self.assertTrue(self._user_client().get('/academy').headers['Location'].endswith('/dashboard'))
        self.assertIn('/login', app.test_client().get('/academy').headers['Location'])

    def test_academy_apis_are_academy_only(self):
        from models import User
        with app.app_context():
            uid = User.query.filter_by(username="admin").one().id
        for client in (self.app, self._user_client()):
            self.assertEqual(client.get('/api/academy/colleges').status_code, 403)
            self.assertEqual(client.post('/api/academy/colleges', json={"name": "x"}).status_code, 403)
            self.assertEqual(client.put(f'/api/academy/colleges/{self.college_id}', json={"name": "x"}).status_code, 403)
            self.assertEqual(client.get('/api/academy/users').status_code, 403)
            self.assertEqual(client.post(f'/api/academy/users/{uid}/reset-password', json={"password": "123456"}).status_code, 403)

    def test_academy_manages_colleges(self):
        academy = self._academy_client()
        self._one_student()
        listed = {c["name"]: c for c in academy.get('/api/academy/colleges').get_json()}
        self.assertEqual(listed["كلية الاختبار"]["students"], 1)
        self.assertEqual(listed["كلية الاختبار"]["users"], 1)  # the test college admin
        # create
        res = academy.post('/api/academy/colleges', json={"name": " كلية الدفاع الوطني ", "director_title": "مدير الكلية"})
        self.assertEqual(res.status_code, 201, res.data)
        new_id = res.get_json()["id"]
        self.assertEqual(res.get_json()["name"], "كلية الدفاع الوطني")
        for bad in ({}, {"name": "  "}, {"name": "كلية الدفاع الوطني"}, {"name": "x" * 101}):
            self.assertEqual(academy.post('/api/academy/colleges', json=bad).status_code, 400, bad)
        # update
        res = academy.put(f'/api/academy/colleges/{new_id}', json={"director_name": "لواء / اختبار"})
        self.assertEqual(res.get_json()["director_name"], "لواء / اختبار")
        self.assertEqual(academy.put(f'/api/academy/colleges/{new_id}', json={"name": "كلية الاختبار"}).status_code, 400)
        self.assertEqual(academy.put('/api/academy/colleges/99999', json={"name": "x"}).status_code, 404)

    def test_academy_resets_passwords(self):
        from models import User
        academy = self._academy_client()
        users = {u["username"]: u for u in academy.get('/api/academy/users').get_json()}
        self.assertEqual(users["admin"]["role"], "college_admin")
        self.assertEqual(users["admin"]["college"], "كلية الاختبار")
        uid = users["admin"]["id"]
        self.assertEqual(academy.post(f'/api/academy/users/{uid}/reset-password', json={"password": "123"}).status_code, 400)
        self.assertEqual(academy.post(f'/api/academy/users/{users["academy_admin"]["id"]}/reset-password',
                                      json={"password": "123456"}).status_code, 400)  # not their own account
        self.assertEqual(academy.post('/api/academy/users/99999/reset-password', json={"password": "123456"}).status_code, 404)
        self.assertEqual(academy.post(f'/api/academy/users/{uid}/reset-password', json={"password": "new-pass-9"}).status_code, 200)
        res = app.test_client().post('/login', data={'username': 'admin', 'password': 'new-pass-9'})
        self.assertTrue(res.headers['Location'].endswith('/force-password-change'))

    def test_academy_creates_account_via_json(self):
        academy = self._academy_client()
        res = academy.post('/register', json={"username": "head2", "email": "head2@t.com", "password": "secret1",
                                              "password_confirm": "secret1", "role": "college_admin",
                                              "college_id": str(self.college_id)})
        self.assertEqual(res.status_code, 201, res.data)
        users = {u["username"]: u for u in academy.get('/api/academy/users').get_json()}
        self.assertEqual((users["head2"]["role"], users["head2"]["college"]), ("college_admin", "كلية الاختبار"))

    def test_dashboard_is_read_only_for_regular_users(self):
        user = self._user_client().get('/dashboard').data.decode('utf-8')
        self.assertIn('const IS_ADMIN = false;', user)
        self.assertNotIn('showImportModal()" class', user)
        self.assertNotIn('showAddStudentModal()" class', user)
        self.assertIn('showExportModal()" class', user)  # reading/exporting is allowed
        admin = self.app.get('/dashboard').data.decode('utf-8')
        self.assertIn('showImportModal()" class', admin)
        self.assertIn('showAddStudentModal()" class', admin)

    # --- Multi-college stage 2.3: college header/signature in reports ---

    WAR_COLLEGE_TEXTS = ["الأكاديمية العسكرية للدراسات العليا والإستراتيجية", "كلية الحرب العليا",
                         "لواء أح / أسامة مصطفى على", "مدير كلية الحرب العليا",
                         "يومية تمام الدارسين للدورة (50) حرب عليا"]

    def test_original_college_reports_unchanged(self):
        """The migrated college gets exactly the texts that used to be hard-coded."""
        import tempfile, os
        from main import init_db
        from models import User
        with tempfile.TemporaryDirectory() as d:
            file_app = self._app_on_file(os.path.join(d, "war.db"))
            file_app.config["TESTING"] = True
            init_db(file_app)
            with file_app.app_context():
                User.query.filter_by(username="admin").one().password_changed = True
                db.session.commit()
            c = file_app.test_client()
            c.post('/login', data={'username': 'admin', 'password': 'admin'})
            html = c.get('/dashboard').data.decode('utf-8')
            for text in self.WAR_COLLEGE_TEXTS:
                self.assertIn(text, html, text)
            self.assertIn('"isOriginal": true', html)
            with file_app.app_context():
                db.session.remove(); db.engine.dispose()

    def test_other_college_reports_use_its_own_data(self):
        from models import College, User
        with app.app_context():
            ndc = College(name="كلية الدفاع الوطني", header_line="ترويسة الدفاع", director_name="لواء / مدير الدفاع",
                          director_title="مدير كلية الدفاع الوطني", report_title="يومية الدفاع الوطني")
            db.session.add(ndc)
            db.session.flush()
            u = User(username="ndc_admin", email="ndc@t.com", role="college_admin", password_changed=True, college_id=ndc.id)
            u.set_password("ndc_pw")
            db.session.add(u)
            db.session.commit()
        c = app.test_client()
        c.post('/login', data={'username': 'ndc_admin', 'password': 'ndc_pw'})
        html = c.get('/dashboard').data.decode('utf-8')
        for text in ["ترويسة الدفاع", "لواء / مدير الدفاع", "مدير كلية الدفاع الوطني", "يومية الدفاع الوطني",
                     "كلية الدفاع الوطني"]:
            self.assertIn(text, html, text)
        for text in self.WAR_COLLEGE_TEXTS:
            self.assertNotIn(text, html, text)
        self.assertIn('"isOriginal": false', html)

    def test_college_texts_are_escaped_in_dashboard(self):
        from models import College
        with app.app_context():
            c = db.session.get(College, self.college_id)
            c.name = '<script>alert(1)</script>'
            c.director_name = '</script><img src=x onerror=alert(2)>'
            db.session.commit()
        html = self.app.get('/dashboard').data.decode('utf-8')
        self.assertNotIn('<script>alert(1)</script>', html)
        self.assertNotIn('<img src=x onerror=alert(2)>', html)
        self.assertNotIn('</script><img', html)  # tojson escapes "<" so the JSON cannot close the script tag

    def test_academy_edits_report_title(self):
        academy = self._academy_client()
        res = academy.put(f'/api/academy/colleges/{self.college_id}', json={"report_title": "يومية الاختبار (51)"})
        self.assertEqual(res.status_code, 200, res.data)
        self.assertEqual(res.get_json()["report_title"], "يومية الاختبار (51)")
        self.assertIn("يومية الاختبار (51)", self.app.get('/dashboard').data.decode('utf-8'))
        self.assertEqual(academy.put(f'/api/academy/colleges/{self.college_id}', json={"report_title": "x" * 201}).status_code, 400)

    def test_report_title_column_added_to_existing_college_table(self):
        import tempfile, os, sqlite3
        from main import init_db
        with tempfile.TemporaryDirectory() as d:
            path = os.path.join(d, "stage1.db")
            self._old_schema_db(path)
            c = sqlite3.connect(path)
            c.executescript("CREATE TABLE college (id INTEGER PRIMARY KEY, name VARCHAR(100) UNIQUE NOT NULL, "
                            "header_line VARCHAR(150), director_name VARCHAR(150), director_title VARCHAR(150), created_at DATETIME);"
                            "INSERT INTO college (name) VALUES ('كلية قائمة');")
            c.commit(); c.close()
            file_app = self._app_on_file(path)
            init_db(file_app)
            c = sqlite3.connect(path)
            cols = [r[1] for r in c.execute("PRAGMA table_info(college)")]
            names = [r[0] for r in c.execute("SELECT name FROM college")]
            c.close()
            self.assertIn("report_title", cols)
            self.assertEqual(names, ["كلية قائمة"])  # an existing college is not replaced
            with file_app.app_context():
                db.session.remove(); db.engine.dispose()

    # --- Forced password change cannot be bypassed ---

    def test_temporary_password_blocks_everything_until_changed(self):
        from models import User
        with app.app_context():
            u = User(college_id=self.college_id, username="temp_admin", email="temp@t.com",
                     role="college_admin", password_changed=False)
            u.set_password("temp-pass-1")
            db.session.add(u)
            db.session.commit()
            s = Student(college_id=self.college_id, rank="r", name="دارس", country="c", group_name="g")
            db.session.add(s)
            db.session.commit()
            s_id = s.id
        c = app.test_client()
        c.post('/login', data={'username': 'temp_admin', 'password': 'temp-pass-1'})
        # pages redirect to the change-password page
        for url in ['/dashboard', '/academy', '/register']:
            res = c.get(url)
            self.assertEqual(res.status_code, 302, url)
            self.assertTrue(res.headers['Location'].endswith('/force-password-change'), url)
        # API reads and writes are refused
        self.assertEqual(c.get('/api/students').status_code, 403)
        self.assertEqual(c.get('/api/attendance').status_code, 403)
        self.assertEqual(c.post('/api/export', json={"start_date": "2026-07-01", "end_date": "2026-07-02"}).status_code, 403)
        self.assertEqual(c.put(f'/api/students/{s_id}', json={"name": "x"}).status_code, 403)
        self.assertEqual(c.post('/api/students/clear-all').status_code, 403)
        with app.app_context():
            self.assertEqual(db.session.get(Student, s_id).name, "دارس")
        # the change-password page and logout stay reachable
        self.assertEqual(c.get('/force-password-change').status_code, 200)
        res = c.post('/force-password-change', data={'current_password': 'temp-pass-1',
                                                      'new_password': 'final-pass-1', 'confirm_password': 'final-pass-1'})
        self.assertEqual(res.status_code, 302)
        # after changing it, everything works
        self.assertEqual(c.get('/dashboard').status_code, 200)
        self.assertEqual(len(c.get('/api/students').get_json()), 1)
        self.assertEqual(c.get('/logout').status_code, 302)

    def test_temporary_password_can_use_change_password_api(self):
        from models import User
        with app.app_context():
            u = User(college_id=self.college_id, username="temp_user", email="tu@t.com", role="user", password_changed=False)
            u.set_password("temp-pass-1")
            db.session.add(u)
            db.session.commit()
        c = app.test_client()
        c.post('/login', data={'username': 'temp_user', 'password': 'temp-pass-1'})
        res = c.post('/api/change-password', json={"current_password": "temp-pass-1", "new_password": "final-pass-2",
                                                    "confirm_password": "final-pass-2"})
        self.assertEqual(res.status_code, 200, res.data)
        self.assertEqual(c.get('/api/students').status_code, 200)

    # --- Multi-college stage 3.1: academy daily monitoring ---

    def _two_colleges_with_attendance(self):
        """Test college: 4 students (3 Egyptian, 1 foreign); second college: 2 students.
        On 2026-07-20 (Monday): absent + late in college A, medical in college B."""
        from models import College
        with app.app_context():
            b = College(name="كلية ب")
            db.session.add(b)
            db.session.flush()
            a1 = Student(college_id=self.college_id, rank="r", name="أ1", country="مشــــاه", group_name="g")
            a2 = Student(college_id=self.college_id, rank="r", name="أ2", country="دفاع جوي", group_name="g")
            a3 = Student(college_id=self.college_id, rank="r", name="أ3", country="السعودية", group_name="g")
            a4 = Student(college_id=self.college_id, rank="r", name="أ4", country="مدرعات", group_name="g")
            b1 = Student(college_id=b.id, rank="r", name="ب1", country="الكويت", group_name="g")
            b2 = Student(college_id=b.id, rank="r", name="ب2", country="مشاه", group_name="g")
            db.session.add_all([a1, a2, a3, a4, b1, b2])
            db.session.flush()
            day = date(2026, 7, 20)
            db.session.add_all([
                Attendance(student_id=a1.id, date=day, status="absent"),      # weight 4
                Attendance(student_id=a3.id, date=day, status="late"),        # weight 0.5, foreign
                Attendance(student_id=a4.id, date=day, status="present"),     # explicit present
                Attendance(student_id=b1.id, date=day, status="medical"),     # weight 1, foreign
                Attendance(student_id=a2.id, date=date(2026, 7, 21), status="absent"),  # other day
            ])
            db.session.commit()
            return b.id

    def test_academy_daily_counts(self):
        b_id = self._two_colleges_with_attendance()
        d = self._academy_client().get('/api/academy/daily?date=2026-07-20').get_json()
        self.assertFalse(d["is_weekend"])
        a = next(c for c in d["colleges"] if c["id"] == self.college_id)
        b = next(c for c in d["colleges"] if c["id"] == b_id)
        self.assertEqual((a["total"], a["present"], a["infractions"]), (4, 2, 2))
        self.assertEqual(a["by_status"], {"absent": 1, "late": 1})
        self.assertEqual(a["deductions"], 4.5)
        self.assertEqual(a["rate"], 50.0)
        self.assertEqual(a["egyptian"], {"total": 3, "present": 2})
        self.assertEqual(a["foreign"], {"total": 1, "present": 0})
        self.assertEqual((b["total"], b["present"], b["by_status"]), (2, 1, {"medical": 1}))
        self.assertEqual(b["foreign"], {"total": 1, "present": 0})
        self.assertEqual(b["egyptian"], {"total": 1, "present": 1})
        t = d["academy"]
        self.assertEqual((t["total"], t["present"], t["infractions"], t["deductions"]), (6, 3, 3, 5.5))
        self.assertEqual(t["by_status"], {"absent": 1, "late": 1, "medical": 1})
        self.assertEqual(t["rate"], 50.0)
        self.assertEqual(t["egyptian"], {"total": 4, "present": 3})
        self.assertEqual(t["foreign"], {"total": 2, "present": 0})
        self.assertIn("absent", d["statuses"])
        self.assertNotIn("present", d["statuses"])

    def test_academy_daily_empty_day_weekend_and_errors(self):
        self._two_colleges_with_attendance()
        academy = self._academy_client()
        d = academy.get('/api/academy/daily?date=2026-07-23').get_json()  # Thursday, no records
        self.assertTrue(d["is_weekend"])
        self.assertEqual((d["academy"]["present"], d["academy"]["infractions"]), (6, 0))
        self.assertEqual(d["academy"]["rate"], 100.0)
        self.assertEqual(academy.get('/api/academy/daily?date=20-07-2026').status_code, 400)
        self.assertEqual(academy.get('/api/academy/daily').status_code, 200)  # defaults to today
        # read-only and academy-only
        self.assertEqual(self.app.get('/api/academy/daily').status_code, 403)
        self.assertEqual(self._user_client().get('/api/academy/daily').status_code, 403)

    def test_foreign_country_rule_and_shared_list(self):
        from config import FOREIGN_COUNTRIES, is_foreign_country
        for country, expected in [("السعودية", True), ("الكويت", True), ("مشــــاه", False), ("دفاع جوي", False),
                                  ("القوات الجوية", False), ("جزر القمر", True), ("دولة جزر القمر", True),
                                  ("السعودية / الرياض", True), ("", False), (None, False)]:
            self.assertEqual(is_foreign_country(country), expected, country)
        html = self.app.get('/dashboard').data.decode('utf-8')
        self.assertIn("const COUNTRY_WHITELIST = " + json.dumps(FOREIGN_COUNTRIES), html)

    # --- Multi-college stage 3.2: period comparison ---

    def test_academy_period_comparison(self):
        b_id = self._two_colleges_with_attendance()
        with app.app_context():
            a1 = Student.query.filter_by(name="أ1").one()
            # Thursday record must be ignored (weekend, same as the Excel export)
            db.session.add(Attendance(student_id=a1.id, date=date(2026, 7, 23), status="absent"))
            # push a1 over the 8 / 12 / 16 thresholds within the period: 4 (20th) + 4 (22nd) + 4 (25th Sat) + 4 (26th Sun) = 16
            for day in (22, 25, 26):
                db.session.add(Attendance(student_id=a1.id, date=date(2026, 7, day), status="absent"))
            db.session.commit()
        # 20 (Mon) .. 26 (Sun): study days = 20, 21, 22, 25, 26 (23 Thu, 24 Fri excluded)
        d = self._academy_client().get('/api/academy/period?start=2026-07-20&end=2026-07-26').get_json()
        self.assertEqual(d["study_days"], 5)
        a = next(c for c in d["colleges"] if c["id"] == self.college_id)
        b = next(c for c in d["colleges"] if c["id"] == b_id)
        self.assertEqual([p["date"] for p in a["series"]], ["2026-07-20", "2026-07-21", "2026-07-22", "2026-07-25", "2026-07-26"])
        # college A (4 students): infractions per day 2 (abs+late), 1 (a2 abs), 1, 1, 1 -> rates 50, 75, 75, 75, 75
        self.assertEqual([p["rate"] for p in a["series"]], [50.0, 75.0, 75.0, 75.0, 75.0])
        self.assertEqual(a["avg_rate"], 70.0)
        self.assertEqual(a["infractions"], 6)
        self.assertEqual(a["by_status"], {"absent": 5, "late": 1})
        self.assertEqual(a["deductions"], 20.5)
        self.assertEqual(a["levels"], {"red": 1, "yellow": 0, "green": 0})   # a1: 16
        self.assertEqual(a["days_with_records"], 5)
        # college B: one medical on the 20th only
        self.assertEqual((b["infractions"], b["deductions"], b["days_with_records"]), (1, 1.0, 1))
        self.assertEqual([p["rate"] for p in b["series"]], [50.0, 100.0, 100.0, 100.0, 100.0])
        t = d["academy"]
        self.assertEqual((t["students"], t["infractions"], t["deductions"]), (6, 7, 21.5))
        self.assertEqual(t["levels"]["red"], 1)

    def test_academy_period_matches_excel_period_deductions(self):
        """Sum of the export's per-student 'period deductions' = the academy's college deductions."""
        self._two_colleges_with_attendance()
        res = self.app.post('/api/export', json={"start_date": "2026-07-19", "end_date": "2026-07-26"})
        ws = openpyxl.load_workbook(io.BytesIO(res.data)).active
        header = [c.value for c in ws[1]]
        col = next(i for i, h in enumerate(header) if h and str(h).startswith("خصم الفترة"))
        excel_total = sum(float(r[col]) for r in ws.iter_rows(min_row=2, values_only=True))
        d = self._academy_client().get('/api/academy/period?start=2026-07-19&end=2026-07-26').get_json()
        a = next(c for c in d["colleges"] if c["id"] == self.college_id)
        self.assertEqual(a["deductions"], excel_total)

    def test_export_violations(self):
        """One row per day with a deducting status; repetition counted per student and status in the period."""
        from models import College
        with app.app_context():
            other = College(name="كلية أخرى")
            db.session.add(other)
            db.session.flush()
            egy = Student(college_id=self.college_id, rank="r", name="مصري", country="مشاه", group_name="g",
                          bio_data=json.dumps({"الرقم القومي": "29001010100011"}, ensure_ascii=False))
            foreign = Student(college_id=self.college_id, rank="r", name="وافد", country="الكويت", group_name="g",
                              bio_data=json.dumps({"رقم جواز السفر": "K1234567"}, ensure_ascii=False))
            no_id = Student(college_id=self.college_id, rank="r", name="بدون", country="اليمن", group_name="g")
            outsider = Student(college_id=other.id, rank="r", name="خارجي", country="مشاه", group_name="g",
                               bio_data=json.dumps({"الرقم القومي": "29999999999999"}))
            db.session.add_all([egy, foreign, no_id, outsider])
            db.session.flush()
            db.session.add_all([
                Attendance(student_id=egy.id, date=date(2026, 7, 15), status="late"),      # before the period
                Attendance(student_id=egy.id, date=date(2026, 7, 26), status="late"),
                Attendance(student_id=egy.id, date=date(2026, 7, 25), status="medical"),
                Attendance(student_id=egy.id, date=date(2026, 7, 20), status="late"),
                Attendance(student_id=egy.id, date=date(2026, 7, 21), status="present"),   # no deduction
                Attendance(student_id=foreign.id, date=date(2026, 7, 22), status="absent"),
                Attendance(student_id=no_id.id, date=date(2026, 7, 22), status="absent"),
                Attendance(student_id=egy.id, date=date(2026, 8, 5), status="absent"),     # after the period
                Attendance(student_id=outsider.id, date=date(2026, 7, 22), status="absent"),  # other college
            ])
            db.session.commit()
        res = self.app.post('/api/export/violations', json={"start_date": "2026-07-19", "end_date": "2026-07-31"})
        self.assertEqual(res.status_code, 200)
        self.assertEqual((res.headers["X-Violations-Count"], res.headers["X-Missing-Id-Count"]), ("5", "1"))
        wb = openpyxl.load_workbook(io.BytesIO(res.data))
        self.assertEqual(wb.sheetnames, ["العقوبات"])
        rows = list(wb["العقوبات"].iter_rows(values_only=True))
        self.assertEqual(rows[0], ("الرقم القومي", "الاسم", "التاريخ", "المخالفة", "التكرار"))
        from config import STATUSES_CONFIG
        ar = lambda code: STATUSES_CONFIG[code]["ar"]
        self.assertEqual([(r[0], r[1], r[2].date(), r[3], r[4]) for r in rows[1:]], [
            (None, "بدون", date(2026, 7, 22), ar("absent"), 1),
            ("29001010100011", "مصري", date(2026, 7, 20), ar("late"), 1),
            ("29001010100011", "مصري", date(2026, 7, 25), ar("medical"), 1),
            ("29001010100011", "مصري", date(2026, 7, 26), ar("late"), 2),
            ("K1234567", "وافد", date(2026, 7, 22), ar("absent"), 1),
        ])
        self.assertIsInstance(rows[2][0], str)   # stored as text, not a 2.9e13 number
        self.assertEqual(self.app.post('/api/export/violations', json={"start_date": "x"}).status_code, 400)

    def test_academy_period_errors_and_access(self):
        academy = self._academy_client()
        self.assertEqual(academy.get('/api/academy/period?start=2026-07-26&end=2026-07-20').status_code, 400)
        self.assertEqual(academy.get('/api/academy/period?start=x&end=2026-07-20').status_code, 400)
        self.assertEqual(academy.get('/api/academy/period?start=2025-01-01&end=2026-07-20').status_code, 400)  # > 366 days
        d = academy.get('/api/academy/period?start=2026-07-23&end=2026-07-24').get_json()  # only weekend days
        self.assertEqual((d["study_days"], d["academy"]["avg_rate"]), (0, None))
        self.assertEqual(self.app.get('/api/academy/period?start=2026-07-20&end=2026-07-26').status_code, 403)
        self.assertEqual(self._user_client().get('/api/academy/period?start=2026-07-20&end=2026-07-26').status_code, 403)

    # --- Multi-college stage 3.3: academy read-only view of a college ---

    def test_academy_views_college_read_only(self):
        (a_id, b_id, college_b), _ = self._setup_two_colleges()
        academy = self._academy_client()
        # no view chosen: nothing
        self.assertEqual(academy.get('/api/students').get_json(), [])
        self.assertTrue(academy.get('/dashboard').headers['Location'].endswith('/academy'))
        # view college A
        res = academy.get(f'/academy/college/{self.college_id}')
        self.assertTrue(res.headers['Location'].endswith('/dashboard'))
        html = academy.get('/dashboard').data.decode('utf-8')
        self.assertIn('قراءة فقط', html)
        self.assertIn('const IS_ADMIN = false;', html)
        self.assertIn('كلية الاختبار', html)
        self.assertEqual([s["id"] for s in academy.get('/api/students').get_json()], [a_id])
        self.assertEqual(len(academy.get('/api/attendance/range?start=2026-07-01&end=2026-07-31').get_json()), 2)
        self.assertIn("سري_أ", academy.get('/api/students/bio-columns').get_json())
        res = academy.post('/api/export', json={"start_date": "2026-07-19", "end_date": "2026-07-22"})
        ws = openpyxl.load_workbook(io.BytesIO(res.data)).active
        self.assertEqual([r[1] for r in ws.iter_rows(min_row=2, values_only=True)], ["أحمد سامي فوزي"])
        # every write is still refused while viewing, and nothing changes
        before = self._college_a_snapshot()
        codes = self._student_writes(academy, a_id)
        self.assertEqual(set(codes.values()), {403}, codes)
        self.assertEqual(self._college_a_snapshot(), before)
        # switch to college B
        academy.get(f'/academy/college/{college_b}')
        self.assertEqual([s["id"] for s in academy.get('/api/students').get_json()], [b_id])
        # close the view: data hidden again
        res = academy.get('/academy/college/close')
        self.assertTrue(res.headers['Location'].endswith('/academy'))
        self.assertEqual(academy.get('/api/students').get_json(), [])
        self.assertEqual(academy.get('/academy/college/99999').status_code, 404)

    def test_college_accounts_ignore_view_setting(self):
        (a_id, b_id, college_b), client_b = self._setup_two_colleges()
        # even with the academy's session key forced into a college admin's session,
        # a college account keeps seeing only its own college
        with client_b.session_transaction() as sess:
            sess["academy_view_college_id"] = self.college_id
        self.assertEqual([s["id"] for s in client_b.get('/api/students').get_json()], [b_id])
        self.assertEqual(client_b.put(f'/api/students/{a_id}', json={"name": "x"}).status_code, 404)
        # and they cannot open the view route
        res = client_b.get(f'/academy/college/{self.college_id}')
        self.assertTrue(res.headers['Location'].endswith('/dashboard'))
        user = self._user_client()
        self.assertTrue(user.get(f'/academy/college/{college_b}').headers['Location'].endswith('/dashboard'))
        self.assertEqual(len(user.get('/api/students').get_json()), 1)  # own college (A) only

    def test_logout_clears_academy_view(self):
        self._setup_two_colleges()
        academy = self._academy_client()
        academy.get(f'/academy/college/{self.college_id}')
        academy.get('/logout')
        with academy.session_transaction() as sess:
            self.assertNotIn("academy_view_college_id", sess)

    # --- Multi-college stage 3.4: consolidated daily report ---

    def test_academy_report_settings(self):
        academy = self._academy_client()
        st = academy.get('/api/academy/report-settings').get_json()
        self.assertEqual(st["header_line"], "الأكاديمية العسكرية للدراسات العليا والإستراتيجية")
        self.assertEqual((st["signature_name"], st["signature_title"]), ("", ""))
        res = academy.put('/api/academy/report-settings', json={"signature_name": " لواء / مدير الأكاديمية ",
                                                                 "signature_title": "مدير الأكاديمية", "unknown": "x"})
        self.assertEqual(res.status_code, 200)
        st = academy.get('/api/academy/report-settings').get_json()
        self.assertEqual((st["signature_name"], st["signature_title"]), ("لواء / مدير الأكاديمية", "مدير الأكاديمية"))
        self.assertNotIn("unknown", st)
        self.assertEqual(academy.put('/api/academy/report-settings', json={"title": "x" * 201}).status_code, 400)
        # unified statuses are untouched by this separate settings row
        self.assertIn("present", academy.get('/api/settings').get_json())
        for client in (self.app, self._user_client()):
            self.assertEqual(client.get('/api/academy/report-settings').status_code, 403)
            self.assertEqual(client.put('/api/academy/report-settings', json={"title": "x"}).status_code, 403)

    def test_academy_daily_report_lists_infractions(self):
        b_id = self._two_colleges_with_attendance()
        academy = self._academy_client()
        d = academy.get('/api/academy/daily-report?date=2026-07-20').get_json()
        a = next(c for c in d["colleges"] if c["id"] == self.college_id)
        b = next(c for c in d["colleges"] if c["id"] == b_id)
        self.assertEqual([(s["name"], s["status"], s["weight"], s["foreign"]) for s in a["infraction_list"]],
                         [("أ1", "غائب", 4.0, False), ("أ3", "تأخير", 0.5, True)])
        self.assertEqual([(s["name"], s["status"], s["foreign"]) for s in b["infraction_list"]], [("ب1", "عيادة", True)])
        # same numbers as the daily monitoring
        self.assertEqual((a["present"], a["infractions"], a["egyptian"], a["foreign"]),
                         (2, 2, {"total": 3, "present": 2}, {"total": 1, "present": 0}))
        self.assertIn("signature_name", d["settings"])
        self.assertEqual(academy.get('/api/academy/daily-report?date=bad').status_code, 400)
        self.assertEqual(self.app.get('/api/academy/daily-report').status_code, 403)

    # --- Stage 4.1: concurrent use on a real database file ---

    def test_concurrent_writes_from_several_colleges(self):
        """3 colleges x 4 parallel clients each save 15 attendance records at the same
        time on a file database: no request may fail and no record may be lost."""
        import tempfile, os, threading, sqlite3
        from datetime import timedelta
        from main import init_db
        from models import College, User
        with tempfile.TemporaryDirectory() as d:
            path = os.path.join(d, "load.db")
            file_app = self._app_on_file(path)
            file_app.config["TESTING"] = True
            init_db(file_app)
            plan = []  # (username, [student ids])
            with file_app.app_context():
                for ci in range(3):
                    college = College(name=f"كلية الحمل {ci}")
                    db.session.add(college)
                    db.session.flush()
                    for t in range(4):
                        u = User(username=f"load_{ci}_{t}", email=f"load_{ci}_{t}@t.com", role="college_admin",
                                 password_changed=True, college_id=college.id)
                        u.set_password("load-pass")
                        db.session.add(u)
                        students = [Student(college_id=college.id, rank="r", name=f"د{ci}-{t}-{k}", country="c",
                                            group_name="g") for k in range(15)]
                        db.session.add_all(students)
                        db.session.flush()
                        plan.append((u.username, [s.id for s in students]))
                db.session.commit()
            errors, barrier = [], threading.Barrier(len(plan))

            def worker(username, student_ids):
                c = file_app.test_client()
                c.post('/login', data={'username': username, 'password': 'load-pass'})
                barrier.wait()  # start all writers together
                for i, sid in enumerate(student_ids):
                    day = (date(2026, 7, 20) + timedelta(days=i % 3)).isoformat()
                    res = c.post('/api/attendance', json={"student_id": sid, "date": day, "status": "absent"})
                    if res.status_code != 201:
                        errors.append((username, res.status_code, res.data[:80]))

            threads = [threading.Thread(target=worker, args=p) for p in plan]
            for t in threads: t.start()
            for t in threads: t.join(timeout=120)
            self.assertEqual(errors, [])
            with file_app.app_context():
                self.assertEqual(Attendance.query.count(), 3 * 4 * 15)
                db.session.remove(); db.engine.dispose()
            check = sqlite3.connect(path)
            mode = check.execute("PRAGMA journal_mode").fetchone()[0]
            check.close()
            self.assertEqual(mode, "wal")

    # --- Stage 4.2: daily backups ---

    def _backup_env(self, d, rows=5):
        """A file database with some rows + an instance folder configured to back up into d/share."""
        import os, sqlite3
        db_path = os.path.join(d, "live.db")
        c = sqlite3.connect(db_path)
        c.executescript("PRAGMA journal_mode=WAL; CREATE TABLE t (id INTEGER PRIMARY KEY, v TEXT);")
        c.executemany("INSERT INTO t (v) VALUES (?)", [(f"r{i}",) for i in range(rows)])
        c.commit(); c.close()
        inst, share = os.path.join(d, "instance"), os.path.join(d, "share")
        os.makedirs(inst); os.makedirs(share)
        with open(os.path.join(inst, "server_config.json"), "w", encoding="utf-8") as f:
            json.dump({"backup_dir": share, "backup_keep_days": 30}, f)
        return db_path, inst, share

    def test_backup_creates_checked_copy(self):
        import tempfile, os, sqlite3, backup
        with tempfile.TemporaryDirectory() as d:
            db_path, inst, share = self._backup_env(d, rows=7)
            status = backup.run_backup(db_path, inst, today=date(2026, 10, 22))
            self.assertTrue(status["ok"], status)
            target = os.path.join(share, "attendance_2026-10-22.db")
            self.assertEqual(status["last_file"], target)
            c = sqlite3.connect(target)
            self.assertEqual(c.execute("PRAGMA integrity_check").fetchone()[0], "ok")
            self.assertEqual(c.execute("SELECT count(*) FROM t").fetchone()[0], 7)
            c.close()
            self.assertEqual(sorted(os.listdir(share)), ["attendance_2026-10-22.db"])  # no temp files left
            self.assertNotIn("backup_in_progress.db", os.listdir(inst))
            self.assertTrue(backup.load_status(inst)["ok"])

    def test_backup_is_consistent_while_writing(self):
        import tempfile, os, sqlite3, threading, backup
        with tempfile.TemporaryDirectory() as d:
            db_path, inst, share = self._backup_env(d, rows=1000)
            stop = threading.Event()

            def writer():
                c = sqlite3.connect(db_path, timeout=30)
                while not stop.is_set():
                    c.execute("INSERT INTO t (v) VALUES ('x')"); c.commit()
                c.close()
            t = threading.Thread(target=writer); t.start()
            try:
                statuses = [backup.run_backup(db_path, inst, today=date(2026, 10, 22)) for _ in range(5)]
            finally:
                stop.set(); t.join()
            self.assertTrue(all(s["ok"] for s in statuses), statuses)
            c = sqlite3.connect(os.path.join(share, "attendance_2026-10-22.db"))
            self.assertEqual(c.execute("PRAGMA integrity_check").fetchone()[0], "ok")
            self.assertGreaterEqual(c.execute("SELECT count(*) FROM t").fetchone()[0], 1000)
            c.close()

    def test_backup_prunes_only_old_backup_files(self):
        import tempfile, os, backup
        with tempfile.TemporaryDirectory() as d:
            for name in ["attendance_2026-08-01.db", "attendance_2026-09-22.db", "attendance_2026-09-23.db",
                         "attendance_2026-10-21.db", "notes.txt", "attendance_live.db", "attendance_2026-01-01.db.partial",
                         "other_2026-01-01.db"]:
                open(os.path.join(d, name), "w").close()
            removed = backup.prune_backups(d, 30, today=date(2026, 10, 22))  # cutoff 2026-09-22
            self.assertEqual(sorted(removed), ["attendance_2026-08-01.db"])
            self.assertEqual(sorted(os.listdir(d)), ["attendance_2026-01-01.db.partial", "attendance_2026-09-22.db",
                                                      "attendance_2026-09-23.db", "attendance_2026-10-21.db",
                                                      "attendance_live.db", "notes.txt", "other_2026-01-01.db"])

    def test_backup_failure_is_reported_not_raised(self):
        import tempfile, os, backup
        with tempfile.TemporaryDirectory() as d:
            db_path, inst, share = self._backup_env(d)
            # missing folder (share unreachable)
            with open(os.path.join(inst, "server_config.json"), "w", encoding="utf-8") as f:
                json.dump({"backup_dir": os.path.join(d, "no-such-share")}, f)
            status = backup.run_backup(db_path, inst)
            self.assertFalse(status["ok"])
            self.assertIn("غير متاح", status["error"])
            self.assertFalse(backup.load_status(inst)["ok"])
            # no folder configured; config file created with defaults when missing
            os.remove(os.path.join(inst, "server_config.json"))
            status = backup.run_backup(db_path, inst)
            self.assertFalse(status["ok"])
            self.assertEqual(backup.load_config(inst), {"backup_dir": "", "backup_keep_days": 30})
            self.assertTrue(os.path.exists(os.path.join(inst, "server_config.json")))
            self.assertEqual(os.listdir(share), [])

    def test_backup_api(self):
        import os, backup
        academy = self._academy_client()
        res = academy.get('/api/academy/backup')
        self.assertEqual(res.status_code, 200)
        self.assertEqual(res.get_json()["keep_days"], 30)
        self.assertEqual(os.path.dirname(res.get_json()["config_file"]), TEST_INSTANCE)
        res = academy.post('/api/academy/backup')  # in-memory test database: nothing to back up
        self.assertEqual(res.status_code, 400)
        for client in (self.app, self._user_client()):
            self.assertEqual(client.get('/api/academy/backup').status_code, 403)
            self.assertEqual(client.post('/api/academy/backup').status_code, 403)

    # --- User guide ---

    def test_help_page_by_role(self):
        import os, re
        self.assertEqual(app.test_client().get('/help').status_code, 302)  # login required
        admin = app.test_client()
        admin.post('/login', data={'username': 'admin', 'password': 'admin'})
        clients = {"user": self._user_client(), "admin": admin, "academy": self._academy_client()}
        pages = {}
        for role, c in clients.items():
            res = c.get('/help')
            self.assertEqual(res.status_code, 200, role)
            pages[role] = res.data.decode("utf-8")
        # each role opens on its own part; the academy and server parts are academy-only
        parts = {role: set(re.findall(r'data-part="(\w+)"', html)) for role, html in pages.items()}
        self.assertEqual(parts["user"], {"user"})
        self.assertEqual(parts["admin"], {"user", "admin"})
        self.assertEqual(parts["academy"], {"user", "admin", "academy", "server"})
        for role, part in (("user", "user"), ("admin", "admin"), ("academy", "academy")):
            self.assertIn(f'const ROLE_DEFAULT_PART = "{part}"', pages[role])
        # every screenshot the guide shows exists
        static = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "static")
        images = set(re.findall(r'/static/(help/[\w-]+\.jpg)', pages["academy"]))
        self.assertGreater(len(images), 25)
        for img in images:
            self.assertTrue(os.path.exists(os.path.join(static, img)), img)
        # the guide button is on the college page
        self.assertIn('href="/help"', admin.get('/dashboard').data.decode("utf-8"))

    # --- Stage 4.3: login throttling ---

    def _login(self, client, password, username="admin", ip="10.0.0.1", as_json=False):
        env = {"REMOTE_ADDR": ip}
        if as_json:
            return client.post('/login', json={"username": username, "password": password}, environ_base=env)
        return client.post('/login', data={"username": username, "password": password}, environ_base=env)

    def test_login_locked_after_five_failures(self):
        c = app.test_client()
        for _ in range(5):
            self.assertEqual(self._login(c, "wrong").status_code, 200)  # form shows the error page
        # 6th attempt refused, even with the right password
        res = self._login(c, "admin")
        self.assertEqual(res.status_code, 429)
        self.assertIn("حاول مرة أخرى بعد 15 دقيقة", res.data.decode("utf-8"))
        self.assertEqual(self._login(c, "admin", as_json=True).status_code, 429)
        self.assertEqual(c.get('/dashboard').status_code, 302)  # not logged in

    def test_login_lock_is_per_account_and_machine(self):
        c = app.test_client()
        for _ in range(5):
            self._login(c, "wrong", ip="10.0.0.1")
        self.assertEqual(self._login(c, "admin", ip="10.0.0.1").status_code, 429)
        # same account from another machine: not locked (nobody can lock an admin out remotely)
        self.assertEqual(self._login(app.test_client(), "admin", ip="10.0.0.2").status_code, 302)
        # another account from the locked machine: not locked
        from models import User
        with app.app_context():
            u = User(college_id=self.college_id, username="other_acc", email="oa@t.com", role="user", password_changed=True)
            u.set_password("other-pass")
            db.session.add(u)
            db.session.commit()
        self.assertEqual(self._login(app.test_client(), "other-pass", username="other_acc", ip="10.0.0.1").status_code, 302)
        # case/space variations of the username share the same counter
        self.assertEqual(self._login(c, "admin", username=" ADMIN ", ip="10.0.0.1").status_code, 429)

    def test_successful_login_resets_counter_and_lock_expires(self):
        from datetime import datetime, timedelta
        import routes.auth as auth
        c = app.test_client()
        for _ in range(4):
            self._login(c, "wrong")
        self.assertEqual(self._login(c, "admin").status_code, 302)   # success clears the 4 failures
        c.get('/logout')
        for _ in range(4):
            self._login(c, "wrong")
        self.assertEqual(self._login(c, "admin").status_code, 302)   # still allowed (4 < 5)
        c.get('/logout')
        for _ in range(5):
            self._login(c, "wrong")
        self.assertEqual(self._login(c, "admin").status_code, 429)
        # after the window the failures expire
        key = ("admin", "10.0.0.1")
        auth._failed_logins[key] = [t - timedelta(minutes=16) for t in auth._failed_logins[key]]
        self.assertEqual(self._login(c, "admin").status_code, 302)

    def test_unknown_usernames_are_throttled_too(self):
        c = app.test_client()
        for _ in range(5):
            self.assertEqual(self._login(c, "x", username="no_such_user").status_code, 200)
        self.assertEqual(self._login(c, "x", username="no_such_user").status_code, 429)

    def test_register_is_admin_only(self):
        from models import User
        form = {'username': 'newuser', 'email': 'newuser@test.com',
                'password': 'secret123', 'password_confirm': 'secret123'}

        # Anonymous visitor: redirected to login, no account created
        anon = app.test_client()
        res = anon.get('/register')
        self.assertEqual(res.status_code, 302)
        self.assertIn('/login', res.headers['Location'])
        res = anon.post('/register', data=form)
        self.assertEqual(res.status_code, 302)
        res = anon.post('/register', json=form)
        self.assertEqual(res.status_code, 403)

        # Regular (non-admin) user: also refused
        with app.app_context():
            u = User(college_id=self.college_id, username="plain", email="plain@test.com", role="user", password_changed=True)
            u.set_password("plainpass")
            db.session.add(u)
            db.session.commit()
        plain = app.test_client()
        plain.post('/login', data={'username': 'plain', 'password': 'plainpass'})
        res = plain.post('/register', data=form)
        self.assertEqual(res.status_code, 302)
        self.assertIn('/dashboard', res.headers['Location'])

        with app.app_context():
            self.assertIsNone(User.query.filter_by(username='newuser').first())

        # Admin: can create the account; new user must change password on first login
        res = self.app.get('/register')
        self.assertEqual(res.status_code, 200)
        res = self.app.post('/register', data=form)
        self.assertEqual(res.status_code, 200)
        self.assertIn('Account created successfully', res.data.decode('utf-8'))
        with app.app_context():
            created = User.query.filter_by(username='newuser').first()
            self.assertIsNotNone(created)
            self.assertEqual(created.role, 'user')
            self.assertFalse(created.password_changed)

    def test_login_page_has_no_register_link(self):
        res = app.test_client().get('/login')
        self.assertNotIn('/register', res.data.decode('utf-8'))

    def test_dashboard_admin_and_viewer(self):
        # 1. Admin dashboard
        res_admin = self.app.get('/dashboard')
        self.assertEqual(res_admin.status_code, 200)
        content_admin = res_admin.data.decode('utf-8')
        self.assertIn('const IS_ADMIN = true;', content_admin)
        self.assertIn('تعديل بيانات الدارس', content_admin)

        # 2. Viewer dashboard
        with app.app_context():
            from models import User
            viewer = User(college_id=self.college_id, username="dash_viewer", email="dash_viewer@test.com", role="viewer", password_changed=True)
            viewer.set_password("dashpass")
            db.session.add(viewer)
            db.session.commit()
        self.app.post('/login', data={'username': 'dash_viewer', 'password': 'dashpass'})
        res_viewer = self.app.get('/dashboard')
        self.assertEqual(res_viewer.status_code, 200)
        content_viewer = res_viewer.data.decode('utf-8')
        self.assertIn('const IS_ADMIN = false;', content_viewer)

    def test_settings_api(self):
        # Test GET
        response = self.app.get('/api/settings')
        self.assertEqual(response.status_code, 200)
        data = json.loads(response.data)
        self.assertIn('present', data)

        # Test POST
        new_statuses = {"test": {"ar": "اختبار", "en": "Test", "color": "#000000", "weight": 1.0}}
        response = self._academy_client().post('/api/settings', 
                                 data=json.dumps({"statuses": new_statuses}),
                                 content_type='application/json')
        self.assertEqual(response.status_code, 200)
        
        # Verify update
        response = self.app.get('/api/settings')
        data = json.loads(response.data)
        self.assertIn('test', data)

    def test_student_api(self):
        # Create student
        student_data = {
            "rank": "Officer",
            "name": "John Doe",
            "country": "USA",
            "group_name": "Alpha"
        }
        response = self.app.post('/api/students', 
                                 data=json.dumps(student_data),
                                 content_type='application/json')
        self.assertEqual(response.status_code, 201)
        
        # Get students
        response = self.app.get('/api/students')
        data = json.loads(response.data)
        self.assertEqual(len(data), 1)
        self.assertEqual(data[0]['name'], "John Doe")

    def test_update_student_api_admin_only(self):
        with app.app_context():
            from models import Student, User
            s = Student(college_id=self.college_id, rank="نقيب", name="أحمد علي", country="مصر", group_name="جماعة 1", bio_data='{"هاتف": "0100000000"}')
            db.session.add(s)
            viewer = User(college_id=self.college_id, username="viewer_user", email="viewer@test.com", role="viewer", password_changed=True)
            viewer.set_password("viewer123")
            db.session.add(viewer)
            db.session.commit()
            s_id = s.id

        # 1. Update student as admin (current session is admin)
        update_data = {
            "rank": "رائد",
            "name": "أحمد علي محمود",
            "country": "الكويت",
            "group_name": "جماعة 2",
            "manual_deduction": 2.5,
            "bio_data": {
                "الرقم العسكري": "12345",
                "الهاتف": "0123456789",
                "العنوان": "القاهرة"
            }
        }
        res_admin = self.app.put(f'/api/students/{s_id}',
                                 data=json.dumps(update_data),
                                 content_type='application/json')
        self.assertEqual(res_admin.status_code, 200)
        res_data = json.loads(res_admin.data)
        self.assertIn("student", res_data)
        self.assertEqual(res_data["student"]["name"], "أحمد علي محمود")
        self.assertEqual(res_data["student"]["rank"], "رائد")
        self.assertEqual(res_data["student"]["manual_deduction"], 2.5)
        self.assertEqual(res_data["student"]["bio_data"]["الرقم العسكري"], "12345")

        # Verify database record updated
        with app.app_context():
            from models import Student
            updated_s = db.session.get(Student, s_id)
            self.assertEqual(updated_s.name, "أحمد علي محمود")
            self.assertEqual(updated_s.rank, "رائد")
            self.assertEqual(updated_s.country, "الكويت")
            self.assertEqual(updated_s.group_name, "جماعة 2")
            self.assertEqual(updated_s.manual_deduction, 2.5)
            bio = json.loads(updated_s.bio_data)
            self.assertEqual(bio["الرقم العسكري"], "12345")

        # 2. Validation error test (empty name)
        res_invalid = self.app.put(f'/api/students/{s_id}',
                                   data=json.dumps({"name": "  "}),
                                   content_type='application/json')
        self.assertEqual(res_invalid.status_code, 400)

        # 3. Non-admin user access (forbidden 403)
        self.app.post('/login', data={'username': 'viewer_user', 'password': 'viewer123'})
        res_viewer = self.app.put(f'/api/students/{s_id}',
                                  data=json.dumps({"name": "تغيير غير مصرح"}),
                                  content_type='application/json')
        self.assertEqual(res_viewer.status_code, 403)
        viewer_data = json.loads(res_viewer.data)
        self.assertIn("error", viewer_data)

        # 4. Unauthenticated access (redirect to login or 401)
        self.app.get('/logout')
        res_anon = self.app.put(f'/api/students/{s_id}',
                                data=json.dumps({"name": "تغيير غير مصرح 2"}),
                                content_type='application/json')
        self.assertIn(res_anon.status_code, (302, 401))

    def test_student_photo_api(self):
        # Setup admin session
        self.app.post('/login', data={'username': 'admin', 'password': 'admin'})
        with app.app_context():
            from models import Student
            s = Student(college_id=self.college_id, rank="مقدم", name="طالب صورة", country="مصر", group_name="جماعة 1")
            db.session.add(s)
            db.session.commit()
            s_id = s.id

        # 1. Update photo via PUT
        sample_b64 = "data:image/jpeg;base64,/9j/4AAQSkZJRgABAQEASABIAAD/2wBD"
        res_put = self.app.put(f'/api/students/{s_id}',
                               data=json.dumps({"photo": sample_b64}),
                               content_type='application/json')
        self.assertEqual(res_put.status_code, 200)
        data_put = json.loads(res_put.data)
        self.assertEqual(data_put["student"]["photo"], sample_b64)

        # 2. Verify in GET /api/students
        res_get = self.app.get('/api/students')
        self.assertEqual(res_get.status_code, 200)
        students_list = json.loads(res_get.data)
        matched = next((st for st in students_list if st["id"] == s_id), None)
        self.assertIsNotNone(matched)
        self.assertEqual(matched["photo"], sample_b64)

        # 3. Upload photo via POST /api/students/<id>/photo (JSON)
        new_b64 = "data:image/png;base64,iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCA=="
        res_photo = self.app.post(f'/api/students/{s_id}/photo',
                                  data=json.dumps({"photo": new_b64}),
                                  content_type='application/json')
        self.assertEqual(res_photo.status_code, 200)
        self.assertEqual(json.loads(res_photo.data)["photo"], new_b64)

        # 4. Upload photo via multipart file
        dummy_file = io.BytesIO(b"fake image data")
        res_file = self.app.post(f'/api/students/{s_id}/photo',
                                 data={'file': (dummy_file, 'test.jpg', 'image/jpeg')},
                                 content_type='multipart/form-data')
        self.assertEqual(res_file.status_code, 200)
        photo_res = json.loads(res_file.data)["photo"]
        self.assertTrue(photo_res.startswith("data:image/jpeg;base64,"))

        # 5. Delete photo via DELETE /api/students/<id>/photo
        res_del = self.app.delete(f'/api/students/{s_id}/photo')
        self.assertEqual(res_del.status_code, 200)
        with app.app_context():
            from models import Student
            s_updated = db.session.get(Student, s_id)
            self.assertIsNone(s_updated.photo)

    def test_student_photo_rejects_non_image_values(self):
        with app.app_context():
            s = Student(college_id=self.college_id, rank="مقدم", name="طالب", country="مصر", group_name="جماعة 1")
            db.session.add(s)
            db.session.commit()
            s_id = s.id

        bad_values = [
            'x" onerror="alert(1)',
            'javascript:alert(1)',
            'https://evil.example/a.png',
            'data:text/html;base64,PHNjcmlwdD4=',
            'data:image/svg+xml;base64,PHN2Zz4=',
        ]
        for bad in bad_values:
            res = self.app.put(f'/api/students/{s_id}', json={"photo": bad})
            self.assertEqual(res.status_code, 400, bad)
            res = self.app.post(f'/api/students/{s_id}/photo', json={"photo": bad})
            self.assertEqual(res.status_code, 400, bad)
            res = self.app.post('/api/students', json={"rank": "r", "name": "n", "country": "c",
                                                       "group_name": "g", "photo": bad})
            self.assertEqual(res.status_code, 400, bad)

        res = self.app.post(f'/api/students/{s_id}/photo',
                            data={'file': (io.BytesIO(b"<script>"), 'x.html', 'text/html')},
                            content_type='multipart/form-data')
        self.assertEqual(res.status_code, 400)

        with app.app_context():
            self.assertIsNone(db.session.get(Student, s_id).photo)

    def test_attendance_api(self):
        with app.app_context():
            s = Student(college_id=self.college_id, rank="R1", name="S1", country="C1", group_name="G1")
            db.session.add(s)
            db.session.commit()
            s_id = s.id

        # Record attendance
        att_data = {
            "student_id": s_id,
            "date": "2023-10-01",
            "status": "absent"
        }
        response = self.app.post('/api/attendance', 
                                 data=json.dumps(att_data),
                                 content_type='application/json')
        self.assertEqual(response.status_code, 201)

        # Verify range
        response = self.app.get('/api/attendance/range?start=2023-10-01&end=2023-10-01')
        data = json.loads(response.data)
        self.assertEqual(len(data), 1)
    def test_change_password(self):
        with app.app_context():
            from models import User
            user = User(college_id=self.college_id, username="admin_test", email="admin_test@test.com", role="college_admin")
            user.set_password("oldpass123")
            db.session.add(user)
            db.session.commit()

        # Login as user
        self.app.post('/login', data={'username': 'admin_test', 'password': 'oldpass123'})

        # Test incorrect current password
        res = self.app.post('/api/change-password',
                            data=json.dumps({
                                "current_password": "wrongpassword",
                                "new_password": "newpass123",
                                "confirm_password": "newpass123"
                            }),
                            content_type='application/json')
        self.assertEqual(res.status_code, 400)
        self.assertIn("غير صحيحة", json.loads(res.data)["error"])

        # Test password mismatch
        res = self.app.post('/api/change-password',
                            data=json.dumps({
                                "current_password": "oldpass123",
                                "new_password": "newpass123",
                                "confirm_password": "differentpass"
                            }),
                            content_type='application/json')
        self.assertEqual(res.status_code, 400)
        self.assertIn("غير متطابقة", json.loads(res.data)["error"])

        # Test successful password change
        res = self.app.post('/api/change-password',
                            data=json.dumps({
                                "current_password": "oldpass123",
                                "new_password": "newpass123",
                                "confirm_password": "newpass123"
                            }),
                            content_type='application/json')
        self.assertEqual(res.status_code, 200)

        # Verify login with new password
        self.app.get('/logout')
        res_login = self.app.post('/login', data={'username': 'admin_test', 'password': 'newpass123'}, follow_redirects=True)
        self.assertEqual(res_login.status_code, 200)

    def test_force_password_change(self):
        # Create user with password_changed=False
        with app.app_context():
            from models import User
            user = User(college_id=self.college_id, username="force_test", email="force_test@test.com", role="college_admin")
            user.set_password("oldpass123")
            user.password_changed = False
            db.session.add(user)
            db.session.commit()
            uid = user.id

        # Login
        self.app.post('/login', data={'username': 'force_test', 'password': 'oldpass123'})

        # GET should return 200
        res = self.app.get('/force-password-change')
        self.assertEqual(res.status_code, 200)

        # POST should redirect to dashboard on success
        res = self.app.post('/force-password-change',
                            data={'current_password': 'oldpass123',
                                  'new_password': 'newpass123',
                                  'confirm_password': 'newpass123'})
        self.assertEqual(res.status_code, 302)

        # Confirm new password works
        self.app.get('/logout')
        res_login = self.app.post('/login', data={'username': 'force_test', 'password': 'newpass123'}, follow_redirects=True)
        self.assertEqual(res_login.status_code, 200)

    def test_bio_data_endpoints(self):
        import io
        import openpyxl

        # 1. Create a sample in-memory Excel workbook for bio data
        wb = openpyxl.Workbook()
        ws = wb.active
        ws.append(["الرتبة", "الاسم", "السلاح / الدولة", "الجماعة", "الرقم العسكري", "رقم الهاتف", "العنوان"])
        ws.append(["عقيد أح", "طارق فتحي عبد الحليم", "مشاه", "الأولى", "99887766", "01009988776", "القاهرة"])
        ws.append(["مقدم", "ياسر محمود الشريف", "مدرعات", "الثانية", "55443322", "01115544332", "الجيزة"])

        excel_io = io.BytesIO()
        wb.save(excel_io)
        excel_io.seek(0)

        # 2. Upload to /api/students/import-bio
        res = self.app.post('/api/students/import-bio',
                            data={'file': (excel_io, 'test_bio.xlsx')},
                            content_type='multipart/form-data')
        self.assertEqual(res.status_code, 200)
        data = json.loads(res.data)
        self.assertEqual(data['students_added'], 2)

        # 3. Verify students get bio_data attached
        res_students = self.app.get('/api/students')
        self.assertEqual(res_students.status_code, 200)
        students_data = json.loads(res_students.data)
        self.assertEqual(len(students_data), 2)
        self.assertIn("الرقم العسكري", students_data[0]['bio_data'])
        self.assertEqual(students_data[0]['bio_data']["الرقم العسكري"], "99887766")

        # 4. Verify bio columns endpoint
        res_cols = self.app.get('/api/students/bio-columns')
        self.assertEqual(res_cols.status_code, 200)
        cols_data = json.loads(res_cols.data)
        self.assertIn("الرقم العسكري", cols_data)
        self.assertIn("رقم الهاتف", cols_data)
        self.assertIn("العنوان", cols_data)

    def test_delete_and_clear_endpoints(self):
        # 1. Add students to database
        with app.app_context():
            from models import Student
            s1 = Student(college_id=self.college_id, rank="مقدم", name="طالب تجربة 1", country="مصر", group_name="الجناح التجريبي", bio_data='{"هاتف": "123"}')
            s2 = Student(college_id=self.college_id, rank="عقيد", name="طالب تجربة 2", country="مصر", group_name="الجناح التجريبي", bio_data='{"هاتف": "456"}')
            s3 = Student(college_id=self.college_id, rank="رائد", name="طالب تجربة 3", country="الكويت", group_name="جناح آخر", bio_data='{"هاتف": "789"}')
            db.session.add_all([s1, s2, s3])
            db.session.commit()
            id1, id2, id3 = s1.id, s2.id, s3.id

        # 2. Test clear bio data for a student
        res_clear_bio = self.app.post('/api/students/clear-bio',
                                      data=json.dumps({"student_ids": [id1]}),
                                      content_type='application/json')
        self.assertEqual(res_clear_bio.status_code, 200)
        with app.app_context():
            from models import Student
            s = db.session.get(Student, id1)
            self.assertIsNone(s.bio_data)

        # 3. Test bulk delete by IDs
        res_bulk = self.app.post('/api/students/bulk-delete',
                                 data=json.dumps({"student_ids": [id1, id3]}),
                                 content_type='application/json')
        self.assertEqual(res_bulk.status_code, 200)
        with app.app_context():
            from models import Student
            self.assertIsNone(db.session.get(Student, id1))
            self.assertIsNone(db.session.get(Student, id3))
            self.assertIsNotNone(db.session.get(Student, id2))

        # 4. Test delete by group name
        res_grp = self.app.post('/api/students/delete-group',
                                data=json.dumps({"group_name": "الجناح التجريبي"}),
                                content_type='application/json')
        self.assertEqual(res_grp.status_code, 200)
        with app.app_context():
            from models import Student
            self.assertIsNone(db.session.get(Student, id2))

    def test_smart_arabic_matching_and_no_duplicates(self):
        """Verify that Arabic spelling variants match properly and DO NOT create duplicate students."""
        with app.app_context():
            from models import Student
            # Create students with standard spellings
            s1 = Student(college_id=self.college_id, rank="عميد أح", name="أسامة عبد الرحيم صبري نصار", country="مشاه", group_name="الأولى")
            s2 = Student(college_id=self.college_id, rank="عقيد", name="مصطفى الشناوي عبد الغفار البدري", country="مشاه", group_name="الثانية")
            db.session.add_all([s1, s2])
            db.session.commit()

        # Create Excel with spelling variations:
        # - "اسامه عبد الرحيم صبرى نصار" (Alef without hamza, Teh Marbuta as Heh, Yeh as Alef Maksura)
        # - "مصطفىالشناوى عبدالغفار البدرى" (Joined compound names, Alef Maksura)
        wb = openpyxl.Workbook()
        ws = wb.active
        ws.append(["م", "الرقم العسكرى", "الرتبة", "الاسم", "الرقم القومي", "الهاتف", "السلاح"])
        ws.append([1, "900001", "عميد أح", "اسامه عبد الرحيم صبرى نصار", "29001010100011", "01000000001", "مشاه"])
        ws.append([2, "900002", "عقيد أح", "مصطفىالشناوى عبدالغفار البدرى", "29002020200022", "01000000002", "مشاه"])

        excel_io = io.BytesIO()
        wb.save(excel_io)
        excel_io.seek(0)

        res = self.app.post('/api/students/import-bio',
                            data={'file': (excel_io, 'test_variations.xlsx')},
                            content_type='multipart/form-data')
        self.assertEqual(res.status_code, 200)
        data = json.loads(res.data)
        self.assertEqual(data['students_updated'], 2)
        self.assertEqual(data['students_added'], 0)

        # Verify total students is still 2 (NO duplicates created)
        with app.app_context():
            from models import Student
            students = Student.query.all()
            self.assertEqual(len(students), 2)
            # Verify bio_data was merged into original student
            matched_s1 = Student.query.filter_by(name="أسامة عبد الرحيم صبري نصار").first()
            self.assertIsNotNone(matched_s1)
            bio1 = json.loads(matched_s1.bio_data)
            self.assertEqual(bio1.get("الرقم العسكرى"), "900001")
            self.assertEqual(bio1.get("الرقم القومي"), "29001010100011")


if __name__ == '__main__':
    unittest.main()


