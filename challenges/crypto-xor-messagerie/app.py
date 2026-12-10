"""
Défi Crypto — « Messagerie chiffrée de l'ENT » (clé XOR réutilisée).

Scénario : la messagerie « sécurisée » de l'ENT chiffre chaque message par XOR
avec une clé secrète courte, répétée, et TOUJOURS la même. Un message confidentiel
du doyen (qui contient le flag) est affiché chiffré. Le service permet aussi de
chiffrer n'importe quel message.

VULNÉRABILITÉ INTENTIONNELLE : réutilisation de la clé (« two-time pad »).
Chiffrer un texte connu révèle le flux de clé : clé = chiffré XOR clair,
puis message du doyen = chiffré_doyen XOR clé.

Le flag est dynamique (HMAC calculé par l'API sur VM1) et injecté par
l'orchestrateur dans la variable d'environnement FLAG. Rien n'est écrit sur
le disque : compatible read_only + tmpfs.
"""
import os
import secrets
from itertools import cycle

from flask import Flask, jsonify, render_template, request

app = Flask(__name__)
DEFAULT_FLAG = "CTF{local_dev_placeholder_flag}"
FLAG = os.environ.get("FLAG", DEFAULT_FLAG)

# Clé tirée au hasard au démarrage de CHAQUE instance (8 à 12 octets).
# Chaque worker gunicorn a sa propre clé : on force donc 1 seul worker (voir entrypoint.sh).
KEY = secrets.token_bytes(8 + secrets.randbelow(5))

MESSAGE_DOYEN = (
    "Note interne du doyen : le code du coffre contenant les sujets d'examen "
    f"du S5 est {FLAG}. Merci de ne pas le diffuser."
)
TAILLE_MAX = 1024  # octets acceptés par le formulaire de chiffrement


def xor_chiffrer(donnees: bytes) -> bytes:
    """Chiffrement « maison » : XOR octet par octet avec la clé répétée (vulnérable)."""
    return bytes(a ^ b for a, b in zip(donnees, cycle(KEY)))


CHIFFRE_DOYEN = xor_chiffrer(MESSAGE_DOYEN.encode("utf-8")).hex()


@app.route("/")
def index():
    return render_template("index.html", chiffre_doyen=CHIFFRE_DOYEN, taille_max=TAILLE_MAX)


@app.route("/health")
def health():
    return jsonify({"status": "healthy", "service": "ENT Messagerie chiffrée"})


@app.route("/api/message-doyen", methods=["GET"])
def message_doyen():
    return jsonify({"expediteur": "doyen@upjv.local", "chiffre_hex": CHIFFRE_DOYEN})


@app.route("/api/chiffrer", methods=["POST"])
def chiffrer():
    """Chiffre un message fourni par l'utilisateur, avec LA MÊME clé que le message du doyen."""
    data = request.get_json(silent=True) or request.form
    message = (data.get("message") or "")
    brut = message.encode("utf-8")
    if not brut:
        return jsonify({"error": "Message vide."}), 400
    if len(brut) > TAILLE_MAX:
        return jsonify({"error": f"Message trop long (maximum {TAILLE_MAX} octets)."}), 400
    return jsonify({"taille": len(brut), "chiffre_hex": xor_chiffrer(brut).hex()})


if __name__ == "__main__":
    app.run(host="0.0.0.0", port=8080)
