"""Test automatisé du défi Crypto XOR : l'exploitation doit retrouver exactement le flag injecté."""
import os
import re
import sys

TEST_FLAG = "CTF{0123456789abcdef0123456789abcdef}"
os.environ["FLAG"] = TEST_FLAG
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

import app  # noqa: E402
from solution import resoudre  # noqa: E402

client = app.app.test_client()

assert client.get("/health").status_code == 200
page = client.get("/").get_data(as_text=True)
assert app.CHIFFRE_DOYEN in page, "Le message chiffré du doyen doit être affiché"
assert TEST_FLAG not in page, "Le flag ne doit JAMAIS apparaître en clair"

# Contrôles d'entrée
assert client.post("/api/chiffrer", json={"message": ""}).status_code == 400
assert client.post("/api/chiffrer", json={"message": "x" * 2000}).status_code == 400

# Le chiffrement est bien déterministe (même clé à chaque appel)
a = client.post("/api/chiffrer", json={"message": "bonjour"}).get_json()["chiffre_hex"]
b = client.post("/api/chiffrer", json={"message": "bonjour"}).get_json()["chiffre_hex"]
assert a == b

# Exploitation complète
doyen = client.get("/api/message-doyen").get_json()["chiffre_hex"]
clair = resoudre(doyen, lambda m: client.post("/api/chiffrer", json={"message": m}).get_json()["chiffre_hex"])
trouve = re.search(r"CTF\{[^}]+\}", clair).group(0)
assert trouve == TEST_FLAG, f"Flag retrouvé incorrect : {trouve}"

print("SUCCESS: Crypto XOR (clé réutilisée) — flag dynamique retrouvé par l'exploitation.")
