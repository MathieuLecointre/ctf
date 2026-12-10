"""Test automatisé du défi Forensic : l'analyse du journal doit retrouver exactement le flag injecté."""
import base64
import os
import sys

TEST_FLAG = "CTF{fedcba9876543210fedcba9876543210}"
os.environ["FLAG"] = TEST_FLAG
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

import app  # noqa: E402
from solution import resoudre  # noqa: E402

client = app.app.test_client()

assert client.get("/health").status_code == 200
assert "access.log" in client.get("/").get_data(as_text=True)

r = client.get("/telecharger/access.log")
assert r.status_code == 200 and "attachment" in r.headers.get("Content-Disposition", "")
journal = r.get_data(as_text=True)

assert journal.count("\n") > 1500, "Le journal doit être assez volumineux pour nécessiter une analyse"
assert TEST_FLAG not in journal, "Le flag ne doit jamais apparaître en clair"
assert base64.urlsafe_b64encode(TEST_FLAG.encode()).decode() not in journal, "Le Base64 complet ne doit pas apparaître d'un bloc"
assert app.generer_journal(TEST_FLAG) == journal, "Le journal doit être identique d'un worker à l'autre"

trouve = resoudre(journal)
assert trouve == TEST_FLAG, f"Flag retrouvé incorrect : {trouve}"

print("SUCCESS: Forensic logs ENT — flag dynamique reconstitué depuis le journal.")
