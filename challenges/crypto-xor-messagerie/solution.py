"""
Solution du défi « Messagerie chiffrée de l'ENT » (clé XOR réutilisée).

Usage : python solution.py https://<id>.chal.10-1-136-58.nip.io
Principe : on fait chiffrer un texte connu (des « A ») aussi long que le message
du doyen. Comme la même clé est réutilisée :
    clair_doyen = chiffre_doyen XOR chiffre_A XOR "AAAA…"
"""
import json
import re
import ssl
import sys
import urllib.request


def appel(url, donnees=None):
    req = urllib.request.Request(url, data=donnees, headers={"Content-Type": "application/json"})
    ctx = ssl.create_default_context()
    with urllib.request.urlopen(req, context=ctx, timeout=10) as r:
        return json.loads(r.read())


def resoudre(chiffre_doyen_hex, chiffrer):
    c1 = bytes.fromhex(chiffre_doyen_hex)
    connu = b"A" * len(c1)
    c2 = bytes.fromhex(chiffrer(connu.decode()))
    clair = bytes(a ^ b ^ k for a, b, k in zip(c1, c2, connu))
    return clair.decode("utf-8", errors="replace")


if __name__ == "__main__":
    base = sys.argv[1].rstrip("/")
    doyen = appel(base + "/api/message-doyen")["chiffre_hex"]
    clair = resoudre(doyen, lambda m: appel(base + "/api/chiffrer", json.dumps({"message": m}).encode())["chiffre_hex"])
    print(clair)
    m = re.search(r"CTF\{[^}]+\}", clair)
    print("Flag :", m.group(0) if m else "non trouvé")
