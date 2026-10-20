import sys
import os
sys.path.insert(0, '.')

from main import create_app
from models import db, User

# In-memory database: this script must never touch instance/attendance.db
app = create_app({"SQLALCHEMY_DATABASE_URI": "sqlite:///:memory:", "SECRET_KEY": "test-secret-key"})
from flask import request, redirect, url_for, render_template, session, jsonify
from flask_login import current_user

with app.app_context():
    db.create_all()
    old_user = User.query.filter((User.username == 'newuser123') | (User.email == 'newuser@example.com')).first()
    if old_user:
        db.session.delete(old_user)
        db.session.commit()

with app.test_client() as client:
    with client.session_transaction() as sess:
        sess.clear()
    
    print("=== Testing Registration ===")
    
    # Test 1: Check current user
    with app.test_request_context():
        print(f"Test 1 - Before registration: current_user.is_authenticated = {current_user.is_authenticated}")
    
    # Test 2: Try to access register page
    response = client.get('/register')
    print(f"Test 2 - Register page status: {response.status_code}")
    print(f"Register page has form: {b'<form method=\"POST\">' in response.data}")
    
    # Test 3: Try to register
    print("\n=== Test 3: Registration POST ===")
    response = client.post('/register', data={
        'username': 'newuser123',
        'email': 'newuser@example.com',
        'password': 'password123',
        'password_confirm': 'password123'
    })
    
    print(f"Registration status: {response.status_code}")
    print(f"Registration location header: {response.headers.get('Location', 'No redirect')}")
    print(f"Registration success message in response: {b'Account created successfully' in response.data}")
    print(f"Registration error message in response: {b'Error' in response.data}")
    
    # Check if we got redirected somewhere
    if response.status_code != 201 and response.status_code != 200:
        print(f"Registration response data (first 500 chars): {response.data[:500]}")
    
    # Test 4: Try to access dashboard after registration
    print("\n=== Test 4: Access Dashboard ===")
    response = client.get('/dashboard')
    print(f"Dashboard access status: {response.status_code}")
    print(f"Dashboard location: {response.headers.get('Location', 'No redirect')}")
    
    # Test 5: Try direct dashboard access
    print("\n=== Test 5: Direct Dashboard Access ===")
    with client.session_transaction() as sess:
        sess.clear()
    
    # Simulate a logged-in user
    with client.session_transaction() as sess:
        sess['user_id'] = '999'
    
    response = client.get('/dashboard')
    print(f"Dashboard with logged in user status: {response.status_code}")