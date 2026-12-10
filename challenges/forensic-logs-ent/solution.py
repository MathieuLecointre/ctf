"""
Solution du défi « Fuite de données sur l'ENT ».

Usage : python solution.py access.log
Démarche d'analyste :
  1. repérer l'IP qui enchaîne les 404 (scan) puis les requêtes sqlmap ;
  2. lister ses requêtes contenant les paramètres d= et n= ;
  3. remettre les morceaux dans l'ordre de n, concaténer, décoder le Base64.
Équivalent shell :
  grep '185.220' access.log | grep -o 'd=[^ &]*&n=[0-9]*' | awk -F'&n=' '{print $2, $1}' | sort -n
"""
import base64
import re
import sys
from collections import Counter


def resoudre(journal: str) -> str:
    lignes = journal.splitlines()
    ip_404 = Counter(l.split()[0] for l in lignes if '" 404 ' in l)
    attaquant = ip_404.most_common(1)[0][0]
    morceaux = {}
    for l in lignes:
        if l.startswith(attaquant + " "):
            m = re.search(r"[?&]d=([A-Za-z0-9_\-=]+)&n=(\d+)", l)
            if m:
                morceaux[int(m.group(2))] = m.group(1)
    b64 = "".join(morceaux[i] for i in sorted(morceaux))
    return base64.urlsafe_b64decode(b64).decode()


if __name__ == "__main__":
    with open(sys.argv[1], encoding="utf-8") as f:
        print("Flag :", resoudre(f.read()))
