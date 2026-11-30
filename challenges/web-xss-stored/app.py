import os
import re
import time
import sqlite3
import threading
import urllib.parse
from flask import Flask, render_template, request, jsonify, make_response
import requests

app = Flask(__name__)
DB_PATH = os.path.join(os.path.dirname(__file__), "feedback.db")
DEFAULT_FLAG = "CTF{st0r3d_xss_c00k13_h1j4ck_succ3ss}"
FLAG = os.environ.get("FLAG", DEFAULT_FLAG)

# Initialisation de la base SQLite
def init_db():
    conn = sqlite3.connect(DB_PATH)
    c = conn.cursor()
    c.execute("""
        CREATE TABLE IF NOT EXISTS comments (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            author TEXT NOT NULL,
            content TEXT NOT NULL,
            created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
            reported INTEGER DEFAULT 0
        )
    """)
    c.execute("""
        CREATE TABLE IF NOT EXISTS webhook_logs (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            ip TEXT,
            method TEXT,
            query_params TEXT,
            headers TEXT,
            body TEXT,
            received_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
        )
    """)
    # Insérer quelques commentaires initiaux légitimes
    c.execute("SELECT count(*) FROM comments")
    if c.fetchone()[0] == 0:
        c.executemany("INSERT INTO comments (author, content) VALUES (?, ?)", [
            ("Léa M.", "Super campus, les nouveaux laboratoires réseau sont au top !"),
            ("Marc D.", "Est-ce que le service de restauration ouvre à 11h30 le vendredi ?"),
            ("Admin (Modération)", "Rappel à tous : restez courtois et respectez la charte informatique.")
        ])
    conn.commit()
    conn.close()

init_db()

def get_db():
    conn = sqlite3.connect(DB_PATH)
    conn.row_factory = sqlite3.Row
    return conn

# -------------------------------------------------------------
# SIMULATEUR DU BOT MODÉRATEUR (ADMIN BOT)
# -------------------------------------------------------------
def bot_visit_comment(comment_id: int):
    """
    Simule la visite du modérateur qui possède le cookie secret ADMIN_TOKEN.
    Le bot inspecte le commentaire signalé et exécute les requêtes induites par le code JS injecté.
    """
    time.sleep(0.1) # Léger délai de prise en charge par le modérateur
    conn = get_db()
    c = conn.cursor()
    c.execute("SELECT content FROM comments WHERE id = ?", (comment_id,))
    row = c.fetchone()
    conn.close()

    if not row:
        return

    content = row["content"]
    admin_cookie = f"ADMIN_TOKEN={FLAG}; session_role=super_admin; path=/"

    # Détection de motifs XSS typiques (fetch, Image, sendBeacon, XMLHttpRequest, location, etc.)
    # Ex: fetch('/api/webhook?c=' + document.cookie)
    # Ex: <img src="x" onerror="fetch('/api/webhook?c=' + document.cookie)">
    # Ex: document.location='/api/webhook?c=' + document.cookie
    urls_to_trigger = []

    # Recherche d'URL dans les fonctions fetch(...) ou .src = ... ou location = ...
    patterns = [
        r'''(?:fetch|location\.href|location|window\.open)\s*\(\s*['"]([^'"]+)['"]\s*\+?\s*(?:document\.cookie)?''',
        r'''(?:fetch|location\.href|location|window\.open)\s*\(\s*`([^`]+)`''',
        r'''src\s*=\s*['"]([^'"]+)['"]\s*\+?\s*(?:document\.cookie)?''',
        r'''['"](/api/webhook[^'"]*)['"]''',
        r'''['"](http://127\.0\.0\.1:[0-9]+/api/webhook[^'"]*)['"]'''
    ]

    for pat in patterns:
        matches = re.findall(pat, content, re.IGNORECASE)
        for m in matches:
            if isinstance(m, str) and ("/api/webhook" in m or "webhook" in m or "http" in m):
                urls_to_trigger.append(m)

    # Si le payload mentionne document.cookie et /api/webhook ou webhook
    if "document.cookie" in content or "cookie" in content.lower():
        # Extrait l'URL cible
        target_match = re.search(r'''['"](/api/webhook\?[^'"]*)['"]''', content)
        if target_match:
            base_target = target_match.group(1)
            # Remplacement ou ajout du cookie
            if "=" in base_target:
                url_complete = base_target.split("=")[0] + "=" + urllib.parse.quote(admin_cookie)
            else:
                url_complete = base_target + "?cookie=" + urllib.parse.quote(admin_cookie)
            urls_to_trigger.append(url_complete)
        elif "/api/webhook" in content:
            urls_to_trigger.append(f"/api/webhook?cookie={urllib.parse.quote(admin_cookie)}")

    # Exécution des requêtes par le bot avec ses cookies admin
    for url in set(urls_to_trigger):
        full_url = url if url.startswith("http") else f"http://127.0.0.1:80{url}"
        
        # Si c'est le webhook local interne (/api/webhook), on enregistre directement l'accès
        if "/api/webhook" in url:
            try:
                parsed = urllib.parse.urlparse(url)
                params = urllib.parse.parse_qs(parsed.query)
                conn = get_db()
                c = conn.cursor()
                c.execute("""
                    INSERT INTO webhook_logs (ip, method, query_params, headers, body)
                    VALUES (?, ?, ?, ?, ?)
                """, (
                    "127.0.0.1",
                    "GET",
                    str(params),
                    f"{{'Cookie': '{admin_cookie}', 'User-Agent': 'AdminBot/2.1'}}",
                    ""
                ))
                conn.commit()
                conn.close()
            except Exception as e:
                pass

        try:
            requests.get(
                full_url,
                headers={
                    "Cookie": admin_cookie,
                    "User-Agent": "Mozilla/5.0 (AdminBot-UPJV-Audit/2.1; headless)"
                },
                timeout=2
            )
        except Exception:
            pass

@app.route("/")
def index():
    resp = make_response(render_template("index.html"))
    # Le joueur anonyme a un cookie standard
    if not request.cookies.get("session_role"):
        resp.set_cookie("session_role", "guest_student")
    return resp

@app.route("/health")
def health():
    return jsonify({"status": "healthy", "service": "Campus Feedback Portal"})

@app.route("/api/comments", methods=["GET"])
def get_comments():
    conn = get_db()
    c = conn.cursor()
    c.execute("SELECT id, author, content, created_at, reported FROM comments ORDER BY id DESC")
    rows = c.fetchall()
    conn.close()
    return jsonify([{
        "id": r["id"],
        "author": r["author"],
        "content": r["content"], # Rendu brut côté front -> vulnérabilité XSS
        "created_at": r["created_at"],
        "reported": bool(r["reported"])
    } for r in rows])

@app.route("/api/comments", methods=["POST"])
def post_comment():
    data = request.get_json(silent=True) or request.form
    author = data.get("author", "Étudiant anonyme")
    content = data.get("content", "")

    if not content:
        return jsonify({"success": False, "message": "Le commentaire ne peut pas être vide."}), 400

    conn = get_db()
    c = conn.cursor()
    c.execute("INSERT INTO comments (author, content, reported) VALUES (?, ?, 1)", (author, content))
    comment_id = c.lastrowid
    conn.commit()
    conn.close()

    # Déclenchement automatique de la visite du modérateur
    t = threading.Thread(target=bot_visit_comment, args=(comment_id,))
    t.daemon = True
    t.start()

    return jsonify({"success": True, "message": "Commentaire soumis ! Le modérateur l'examine.", "id": comment_id})

@app.route("/api/report", methods=["POST"])
def report_comment():
    data = request.get_json(silent=True) or request.form
    comment_id = data.get("id")
    if not comment_id:
        return jsonify({"success": False, "message": "ID manquant"}), 400

    conn = get_db()
    c = conn.cursor()
    c.execute("UPDATE comments SET reported = 1 WHERE id = ?", (comment_id,))
    conn.commit()
    conn.close()

    t = threading.Thread(target=bot_visit_comment, args=(comment_id,))
    t.daemon = True
    t.start()

    return jsonify({"success": True, "message": "Commentaire signalé. Le modérateur est en cours de consultation."})

# -------------------------------------------------------------
# WEBHOOK D'ÉCOUTE ET D'EXFILTRATION (IN-APP CATCHER)
# -------------------------------------------------------------
@app.route("/api/webhook", methods=["GET", "POST"])
def webhook():
    """Point d'écoute où les étudiants peuvent exfiltrer des cookies ou requêtes."""
    conn = get_db()
    c = conn.cursor()
    c.execute("""
        INSERT INTO webhook_logs (ip, method, query_params, headers, body)
        VALUES (?, ?, ?, ?, ?)
    """, (
        request.remote_addr,
        request.method,
        str(dict(request.args)),
        str(dict(request.headers)),
        request.get_data(as_text=True)
    ))
    conn.commit()
    conn.close()
    return jsonify({"status": "received", "timestamp": time.time()})

@app.route("/api/webhook/logs", methods=["GET"])
def get_webhook_logs():
    conn = get_db()
    c = conn.cursor()
    c.execute("SELECT id, ip, method, query_params, headers, body, received_at FROM webhook_logs ORDER BY id DESC LIMIT 50")
    rows = c.fetchall()
    conn.close()
    return jsonify([{
        "id": r["id"],
        "ip": r["ip"],
        "method": r["method"],
        "query_params": r["query_params"],
        "headers": r["headers"],
        "body": r["body"],
        "received_at": r["received_at"]
    } for r in rows])

@app.route("/api/webhook/clear", methods=["POST"])
def clear_webhook_logs():
    conn = get_db()
    c = conn.cursor()
    c.execute("DELETE FROM webhook_logs")
    conn.commit()
    conn.close()
    return jsonify({"success": True, "message": "Journal du webhook vidé."})

if __name__ == "__main__":
    app.run(host="0.0.0.0", port=80, debug=False)
