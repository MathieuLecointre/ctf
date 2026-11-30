import os
import sqlite3
from flask import Flask, render_template, request, jsonify
from init_db import DB_PATH, init_database

app = Flask(__name__)

# Assure l'existence de la base au lancement
if not os.path.exists(DB_PATH):
    init_database()

def get_db():
    conn = sqlite3.connect(DB_PATH)
    conn.row_factory = sqlite3.Row
    return conn

@app.route("/")
def index():
    return render_template("index.html")

@app.route("/health")
def health():
    return jsonify({"status": "healthy", "service": "SecuVault Directory"})

@app.route("/api/check_user", methods=["POST", "GET"])
def check_user():
    """
    Point de terminaison vulnérable à une injection SQL aveugle (Blind Boolean-based).
    Le paramètre 'username' est injecté directement dans la requête SQL sans requête préparée.
    """
    if request.method == "POST":
        data = request.get_json(silent=True) or request.form
        username = data.get("username", "")
    else:
        username = request.args.get("username", "")

    if not username:
        return jsonify({"success": False, "exists": False, "message": "Nom d'utilisateur requis."}), 400

    conn = get_db()
    cursor = conn.cursor()

    # VULNÉRABILITÉ INTENTIONNELLE : Concaténation de chaîne sans sanitization
    # Permet l'inférence booléenne : ' OR (SELECT SUBSTR(flag, 1, 1) FROM secret_vault) = 'C' --
    query = f"SELECT id, username, email FROM users WHERE username = '{username}' AND is_active = 1"

    try:
        cursor.execute(query)
        row = cursor.fetchone()
        conn.close()

        if row:
            return jsonify({
                "success": True,
                "exists": True,
                "message": f"Utilisateur trouvé : compte actif.",
                "user": row["username"]
            })
        else:
            return jsonify({
                "success": True,
                "exists": False,
                "message": "Aucun compte correspondant ou compte inactif."
            })
    except Exception as e:
        conn.close()
        # En Blind SQLi, on masque généralement l'erreur détaillée pour forcer l'exploitation booléenne
        return jsonify({
            "success": False,
            "exists": False,
            "message": "Erreur interne lors de la vérification de l'annuaire."
        }), 500

if __name__ == "__main__":
    app.run(host="0.0.0.0", port=80, debug=False)
