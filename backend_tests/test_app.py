import unittest
import json
from app import app, db, Student, Settings, Attendance
from datetime import date

class AttendanceAppTestCase(unittest.TestCase):
    def setUp(self):
        app.config['TESTING'] = True
        app.config['SQLALCHEMY_DATABASE_URI'] = 'sqlite:///:memory:'
        self.app = app.test_client()
        with app.app_context():
            db.create_all()
            from app import User, STATUSES_CONFIG
            # Add default statuses if not exists
            if not Settings.query.filter_by(key="statuses").first():
                settings = Settings(key="statuses", value=json.dumps(STATUSES_CONFIG))
                db.session.add(settings)
            # Create or update default admin user for tests
            admin = User.query.filter_by(username="admin").first()
            if not admin:
                admin = User(username="admin", email="admin@test.com", role="admin", password_changed=True)
                db.session.add(admin)
            else:
                admin.password_changed = True
                admin.role = "admin"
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

    def test_settings_api(self):
        # Test GET
        response = self.app.get('/api/settings')
        self.assertEqual(response.status_code, 200)
        data = json.loads(response.data)
        self.assertIn('present', data)

        # Test POST
        new_statuses = {"test": {"ar": "اختبار", "en": "Test", "color": "000000", "weight": 1.0}}
        response = self.app.post('/api/settings', 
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

    def test_attendance_api(self):
        with app.app_context():
            s = Student(rank="R1", name="S1", country="C1", group_name="G1")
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
            from app import User
            user = User(username="admin_test", email="admin_test@test.com", role="admin")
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
            from app import User
            user = User(username="force_test", email="force_test@test.com", role="admin")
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


if __name__ == '__main__':
    unittest.main()
