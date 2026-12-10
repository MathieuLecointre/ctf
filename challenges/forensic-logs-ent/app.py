"""
Défi Forensic — « Fuite de données sur l'ENT » (analyse de journaux web).

Scénario : l'équipe sécurité de l'UPJV a détecté un trafic anormal sur l'ENT le
08/12/2026. Le joueur télécharge le journal d'accès du serveur web (format
« combined » d'Apache/Nginx, ~2000 lignes) et doit reconstituer ce que
l'attaquant a exfiltré.

Dans le journal : trafic normal des étudiants, puis un attaquant qui scanne
(rafales de 404), injecte du SQL, et fait sortir les données par petits
morceaux Base64 dans le paramètre « d » de requêtes vers une image
(« n » = numéro du morceau, envoyés dans le désordre). Une fausse piste est
glissée dans le trafic d'un étudiant.

Le flag est dynamique (HMAC calculé par l'API sur VM1) et injecté par
l'orchestrateur dans la variable d'environnement FLAG. Le journal est généré
en mémoire, de façon déterministe à partir du flag : identique pour tous les
workers, rien n'est écrit sur le disque (compatible read_only).
"""
import base64
import hashlib
import os
import random
from datetime import datetime, timedelta

from flask import Flask, Response, jsonify, render_template

app = Flask(__name__)
DEFAULT_FLAG = "CTF{local_dev_placeholder_flag}"
FLAG = os.environ.get("FLAG", DEFAULT_FLAG)

DEBUT = datetime(2026, 12, 8, 7, 30, 0)
FIN = datetime(2026, 12, 8, 12, 30, 0)

NAVIGATEURS = [
    "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/131.0 Safari/537.36",
    "Mozilla/5.0 (Windows NT 10.0; Win64; x64; rv:133.0) Gecko/20100101 Firefox/133.0",
    "Mozilla/5.0 (Macintosh; Intel Mac OS X 14_6) AppleWebKit/605.1.15 (KHTML, like Gecko) Version/18.1 Safari/605.1.15",
    "Mozilla/5.0 (iPhone; CPU iPhone OS 18_1 like Mac OS X) AppleWebKit/605.1.15 (KHTML, like Gecko) Mobile/15E148",
    "Mozilla/5.0 (Linux; Android 15; Pixel 8) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/131.0 Mobile Safari/537.36",
]
PAGES = [
    ("/ent/accueil", 200, (4800, 6200)),
    ("/ent/emploi-du-temps", 200, (9000, 14000)),
    ("/ent/notes", 200, (3500, 5200)),
    ("/ent/messagerie", 200, (7000, 9800)),
    ("/ent/moodle/cours/R5.04", 200, (11000, 16000)),
    ("/ent/connexion", 302, (0, 0)),
    ("/static/css/app.css?v=20261201", 304, (0, 0)),
    ("/static/js/app.js?v=20261201", 304, (0, 0)),
    ("/static/img/logo-upjv.png", 200, (18432, 18432)),
    ("/favicon.ico", 200, (1150, 1150)),
]
SCAN = ["/admin", "/administrator", "/phpmyadmin/", "/.env", "/.git/config", "/wp-login.php", "/backup.zip",
        "/config.php.bak", "/server-status", "/api/v1/users", "/ent/admin", "/console", "/debug", "/old/",
        "/test.php", "/.DS_Store", "/db.sql", "/install.php", "/actuator/health", "/robots.txt"]


def _ligne(ip, quand, requete, statut, taille, ua, referer="-"):
    horodatage = quand.strftime("%d/%b/%Y:%H:%M:%S +0100")
    return f'{ip} - - [{horodatage}] "{requete}" {statut} {taille} "{referer}" "{ua}"'


def generer_journal(flag: str) -> str:
    rnd = random.Random(hashlib.sha256(flag.encode()).digest())  # déterministe pour une instance
    evenements = []

    def ajouter(quand, texte):
        evenements.append((quand, len(evenements), texte))

    # 1. Trafic normal : ~120 étudiants du campus (10.12.x.x), ~1900 requêtes
    etudiants = [f"10.12.{rnd.randint(1, 60)}.{rnd.randint(2, 250)}" for _ in range(120)]
    profils = {ip: rnd.choice(NAVIGATEURS) for ip in etudiants}
    duree = int((FIN - DEBUT).total_seconds())
    for _ in range(1900):
        ip = rnd.choice(etudiants)
        quand = DEBUT + timedelta(seconds=rnd.randint(0, duree))
        chemin, statut, (tmin, tmax) = rnd.choice(PAGES)
        ajouter(quand, _ligne(ip, quand, f"GET {chemin} HTTP/1.1", statut, rnd.randint(tmin, tmax) if tmax else 0,
                              profils[ip], "https://ent.upjv.local/ent/accueil"))

    # 2. Fausse piste : un étudiant charge le logo avec un paramètre qui ressemble au flag
    leurre = base64.urlsafe_b64encode(b"CTF{fausse_piste_ce_n_est_pas_le_flag}").decode()
    ip_leurre = rnd.choice(etudiants)
    quand = datetime(2026, 12, 8, 8, 47, rnd.randint(0, 59))
    ajouter(quand, _ligne(ip_leurre, quand, f"GET /static/img/logo-upjv.png?d={leurre} HTTP/1.1", 200, 18432,
                          profils[ip_leurre]))

    # 3. L'attaquant
    attaquant = f"185.220.{rnd.randint(100, 103)}.{rnd.randint(2, 250)}"
    t = datetime(2026, 12, 8, 9, 41, 0)
    for chemin in SCAN:  # reconnaissance : rafale de 404
        for _ in range(2):
            t += timedelta(seconds=rnd.randint(0, 2))
            ajouter(t, _ligne(attaquant, t, f"GET {chemin} HTTP/1.1", 404, 153, "gobuster/3.6"))
    t = datetime(2026, 12, 8, 9, 52, 0)
    injections = ["1%27", "1%27%20OR%20%271%27%3D%271", "1%27%20ORDER%20BY%205--%20-",
                  "1%27%20UNION%20SELECT%20NULL%2CNULL%2CNULL--%20-",
                  "1%27%20UNION%20SELECT%20login%2Cmot_de_passe%2Cemail%20FROM%20comptes--%20-"]
    for charge in injections * 3:  # injection SQL automatisée
        t += timedelta(seconds=rnd.randint(1, 6))
        ajouter(t, _ligne(attaquant, t, f"GET /ent/notes?etudiant={charge} HTTP/1.1", rnd.choice([200, 500]),
                          rnd.randint(300, 48000), "sqlmap/1.8.11#stable (https://sqlmap.org)"))

    # 4. Exfiltration : flag en Base64 découpé en 6 morceaux, envoyés dans le désordre
    b64 = base64.urlsafe_b64encode(flag.encode()).decode()
    taille = -(-len(b64) // 6)
    morceaux = [b64[i:i + taille] for i in range(0, len(b64), taille)]
    ordre = list(range(len(morceaux)))
    rnd.shuffle(ordre)
    t = datetime(2026, 12, 8, 10, 5, 0)
    for n in ordre:
        t += timedelta(minutes=rnd.randint(3, 8), seconds=rnd.randint(0, 59))
        ajouter(t, _ligne(attaquant, t, f"GET /static/img/logo-upjv.png?d={morceaux[n]}&n={n} HTTP/1.1",
                          200, 18432, "curl/8.5.0"))

    evenements.sort()
    return "\n".join(texte for _, _, texte in evenements) + "\n"


JOURNAL = generer_journal(FLAG)
NB_LIGNES = JOURNAL.count("\n")


@app.route("/")
def index():
    return render_template("index.html", nb_lignes=NB_LIGNES)


@app.route("/health")
def health():
    return jsonify({"status": "healthy", "service": "ENT - Cellule incident"})


@app.route("/telecharger/access.log")
def telecharger():
    return Response(JOURNAL, mimetype="text/plain; charset=utf-8",
                    headers={"Content-Disposition": "attachment; filename=access.log"})


if __name__ == "__main__":
    app.run(host="0.0.0.0", port=8080)
