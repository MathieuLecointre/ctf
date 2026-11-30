import os
import secrets
from typing import Dict, Optional

from fastapi import Cookie, FastAPI, HTTPException, Response
from fastapi.responses import HTMLResponse
from pydantic import BaseModel

# Lecture dynamique du flag HMAC injecté au runtime par l'orchestrateur
FLAG = os.getenv("FLAG", "CTF{1d0r_br0k3n_0bj3ct_l3v3l_4uth_2026}")

app = FastAPI(
    title="UPJV — Portail Dossiers Étudiants",
    description="Application pédagogique de revue de code sur le contrôle d'accès API REST.",
    version="1.0.0",
)

# ==============================================================================
# Données en mémoire (aucune base de données externe requise)
# ==============================================================================

USERS_CREDENTIALS: Dict[str, dict] = {
    "etudiant@upjv.local": {
        "password": "etudiant2026",
        "student_id": 1042,
    }
}

# Sessions actives en mémoire : session_token -> student_id
ACTIVE_SESSIONS: Dict[str, int] = {}

# 5 dossiers fictifs en mémoire
STUDENT_RECORDS: Dict[int, dict] = {
    1001: {
        "id": 1001,
        "nom": "Administration & Direction Pédagogique",
        "filiere": "Direction des Études — UPJV",
        "moyenne": 20.0,
        "notes_administratives": (
            f"Dossier réservé à la commission pédagogique. "
            f"Clé d'audit interne : {FLAG}"
        ),
    },
    1040: {
        "id": 1040,
        "nom": "Camille Lefebvre",
        "filiere": "BUT 3 Informatique — Parcours Réalisation d'Applications",
        "moyenne": 14.8,
        "notes_administratives": "Assiduité satisfaisante. Stage de fin d'études validé.",
    },
    1041: {
        "id": 1041,
        "nom": "Lucas Morel",
        "filiere": "BUT 3 Informatique — Parcours Déploiement d'Applications",
        "moyenne": 13.2,
        "notes_administratives": "Projet tutoré en cours de soutenance.",
    },
    1042: {
        "id": 1042,
        "nom": "Jean-Baptiste Martin",
        "filiere": "BUT 3 Informatique — Cybersécurité & Cloud",
        "moyenne": 15.4,
        "notes_administratives": "Étudiant inscrit au module de revue de code API REST. Aucun incident.",
    },
    1043: {
        "id": 1043,
        "nom": "Sarah Benali",
        "filiere": "BUT 3 Informatique — Cybersécurité & Cloud",
        "moyenne": 16.1,
        "notes_administratives": "Mention Bien au semestre 5. Dossier complet.",
    },
}


class LoginPayload(BaseModel):
    email: str
    password: str


# ==============================================================================
# Endpoints API REST & Healthcheck
# ==============================================================================


@app.get("/health")
def healthcheck():
    """Endpoint léger utilisé pour le healthcheck Docker / Traefik."""
    return {"status": "ok"}


@app.post("/api/v1/login")
def login(payload: LoginPayload, response: Response):
    """Authentifie l'utilisateur et dépose un cookie de session simple."""
    user = USERS_CREDENTIALS.get(payload.email.strip().lower())
    if not user or user["password"] != payload.password:
        raise HTTPException(status_code=401, detail="Identifiants invalides.")

    token = secrets.token_hex(24)
    ACTIVE_SESSIONS[token] = user["student_id"]

    response.set_cookie(
        key="session_token",
        value=token,
        httponly=True,
        samesite="lax",
        path="/",
    )
    return {"message": "Connexion réussie", "student_id": user["student_id"]}


@app.post("/api/v1/logout")
def logout(response: Response, session_token: Optional[str] = Cookie(default=None)):
    """Ferme la session courante."""
    if session_token and session_token in ACTIVE_SESSIONS:
        ACTIVE_SESSIONS.pop(session_token, None)
    response.delete_cookie(key="session_token", path="/")
    return {"message": "Déconnexion effectuée"}


@app.get("/api/v1/students/{student_id}/dossier")
def get_student_dossier(
    student_id: int,
    session_token: Optional[str] = Cookie(default=None),
):
    """
    Retourne le dossier d'un étudiant.
    Remarque pédagogique : vérifie uniquement l'authentification (session valide),
    sans contrôler l'appartenance de student_id à l'utilisateur connecté.
    """
    if not session_token or session_token not in ACTIVE_SESSIONS:
        raise HTTPException(
            status_code=401,
            detail="Authentification requise pour consulter un dossier.",
        )

    dossier = STUDENT_RECORDS.get(student_id)
    if not dossier:
        raise HTTPException(status_code=404, detail="Dossier étudiant introuvable.")

    return dossier


# ==============================================================================
# Interface Web Intranet (HTML/CSS/JS servie par FastAPI)
# ==============================================================================


@app.get("/", response_class=HTMLResponse)
def index(session_token: Optional[str] = Cookie(default=None)):
    """Sert la page de connexion ou le tableau de bord si déjà authentifié."""
    logged_student_id = ACTIVE_SESSIONS.get(session_token) if session_token else None

    if logged_student_id is not None:
        return HTMLResponse(content=render_dashboard_html(logged_student_id))
    return HTMLResponse(content=render_login_html())


def render_login_html() -> str:
    return """<!DOCTYPE html>
<html lang="fr">
<head>
  <meta charset="UTF-8" />
  <meta name="viewport" content="width=device-width, initial-scale=1.0" />
  <title>UPJV — Portail Dossiers Étudiants</title>
  <style>
    body {
      margin: 0;
      font-family: -apple-system, BlinkMacSystemFont, "Segoe UI", Roboto, sans-serif;
      background-color: #f1f5f9;
      color: #0f172a;
      display: flex;
      flex-direction: column;
      min-height: 100vh;
    }
    header {
      background-color: #0f2942;
      color: #ffffff;
      padding: 16px 32px;
      border-bottom: 4px solid #c8102e;
    }
    header h1 {
      margin: 0;
      font-size: 1.25rem;
      letter-spacing: 0.02em;
    }
    main {
      flex: 1;
      display: flex;
      align-items: center;
      justify-content: center;
      padding: 24px;
    }
    .card {
      background: #ffffff;
      border: 1px solid #cbd5e1;
      border-radius: 8px;
      padding: 32px;
      width: 100%;
      max-width: 420px;
      box-shadow: 0 4px 12px rgba(15, 23, 42, 0.06);
    }
    .card h2 {
      margin-top: 0;
      font-size: 1.2rem;
      color: #0f2942;
    }
    .demo-box {
      background: #eff6ff;
      border-left: 4px solid #2563eb;
      padding: 12px 14px;
      font-size: 0.875rem;
      margin-bottom: 20px;
      border-radius: 4px;
    }
    .field {
      margin-bottom: 16px;
    }
    label {
      display: block;
      font-size: 0.875rem;
      font-weight: 600;
      margin-bottom: 6px;
    }
    input {
      width: 100%;
      box-sizing: border-box;
      padding: 10px 12px;
      border: 1px solid #cbd5e1;
      border-radius: 6px;
      font-size: 0.95rem;
    }
    button {
      width: 100%;
      padding: 10px 16px;
      background-color: #0f2942;
      color: #ffffff;
      border: none;
      border-radius: 6px;
      font-size: 0.95rem;
      font-weight: 600;
      cursor: pointer;
    }
    button:hover {
      background-color: #1e3a5f;
    }
    .error {
      color: #b91c1c;
      font-size: 0.875rem;
      margin-top: 12px;
      display: none;
    }
  </style>
</head>
<body>
  <header>
    <h1>UPJV — Portail Dossiers Étudiants</h1>
  </header>
  <main>
    <div class="card">
      <h2>Connexion à l'espace universitaire</h2>
      <div class="demo-box">
        <strong>Compte de démonstration :</strong><br />
        Email : <code>etudiant@upjv.local</code><br />
        Mot de passe : <code>etudiant2026</code>
      </div>
      <form id="login-form">
        <div class="field">
          <label for="email">Adresse email universitaire</label>
          <input id="email" type="email" value="etudiant@upjv.local" required />
        </div>
        <div class="field">
          <label for="password">Mot de passe</label>
          <input id="password" type="password" value="etudiant2026" required />
        </div>
        <button type="submit">Se connecter</button>
        <p id="error-msg" class="error"></p>
      </form>
    </div>
  </main>
  <script>
    document.getElementById("login-form").addEventListener("submit", async (e) => {
      e.preventDefault();
      const errorEl = document.getElementById("error-msg");
      errorEl.style.display = "none";

      const res = await fetch("/api/v1/login", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({
          email: document.getElementById("email").value,
          password: document.getElementById("password").value
        })
      });

      if (res.ok) {
        window.location.href = "/";
      } else {
        const data = await res.json().catch(() => ({}));
        errorEl.textContent = data.detail || "Erreur de connexion.";
        errorEl.style.display = "block";
      }
    });
  </script>
</body>
</html>"""


def render_dashboard_html(student_id: int) -> str:
    return f"""<!DOCTYPE html>
<html lang="fr">
<head>
  <meta charset="UTF-8" />
  <meta name="viewport" content="width=device-width, initial-scale=1.0" />
  <title>UPJV — Mon Dossier Étudiant</title>
  <style>
    body {{
      margin: 0;
      font-family: -apple-system, BlinkMacSystemFont, "Segoe UI", Roboto, sans-serif;
      background-color: #f1f5f9;
      color: #0f172a;
    }}
    header {{
      background-color: #0f2942;
      color: #ffffff;
      padding: 16px 32px;
      border-bottom: 4px solid #c8102e;
      display: flex;
      justify-content: space-between;
      align-items: center;
    }}
    header h1 {{
      margin: 0;
      font-size: 1.2rem;
    }}
    .logout-btn {{
      background: transparent;
      border: 1px solid #94a3b8;
      color: #ffffff;
      padding: 6px 14px;
      border-radius: 6px;
      cursor: pointer;
      font-size: 0.85rem;
    }}
    main {{
      max-width: 760px;
      margin: 36px auto;
      padding: 0 20px;
    }}
    .card {{
      background: #ffffff;
      border: 1px solid #cbd5e1;
      border-radius: 8px;
      padding: 28px;
      box-shadow: 0 4px 12px rgba(15, 23, 42, 0.05);
    }}
    .badge {{
      display: inline-block;
      background: #e2e8f0;
      color: #334155;
      font-size: 0.8rem;
      padding: 4px 10px;
      border-radius: 999px;
      font-weight: 600;
    }}
    dl {{
      display: grid;
      grid-template-columns: 200px 1fr;
      gap: 14px 20px;
      margin-top: 24px;
    }}
    dt {{
      font-weight: 600;
      color: #475569;
    }}
    dd {{
      margin: 0;
      color: #0f172a;
    }}
  </style>
</head>
<body>
  <header>
    <h1>UPJV — Portail Dossiers Étudiants</h1>
    <button id="logout-btn" class="logout-btn">Déconnexion</button>
  </header>
  <main>
    <div class="card">
      <div style="display:flex;justify-content:space-between;align-items:center;">
        <h2 style="margin:0;color:#0f2942;">Mon Dossier Pédagogique</h2>
        <span class="badge">ID Étudiant : {student_id}</span>
      </div>
      <div id="dossier-content" style="margin-top:16px;color:#64748b;">
        Chargement du dossier en cours...
      </div>
    </div>
  </main>
  <script>
    async function loadDossier() {{
      const container = document.getElementById("dossier-content");
      try {{
        const res = await fetch("/api/v1/students/{student_id}/dossier");
        if (!res.ok) {{
          container.textContent = "Impossible de charger le dossier (" + res.status + ").";
          return;
        }}
        const data = await res.json();
        container.innerHTML = `
          <dl>
            <dt>Identifiant</dt><dd>${{data.id}}</dd>
            <dt>Nom complet</dt><dd>${{data.nom}}</dd>
            <dt>Filière</dt><dd>${{data.filiere}}</dd>
            <dt>Moyenne générale</dt><dd>${{data.moyenne}} / 20</dd>
            <dt>Notes administratives</dt><dd>${{data.notes_administratives}}</dd>
          </dl>
        `;
      }} catch (err) {{
        container.textContent = "Erreur réseau lors du chargement du dossier.";
      }}
    }}

    document.getElementById("logout-btn").addEventListener("click", async () => {{
      await fetch("/api/v1/logout", {{ method: "POST" }});
      window.location.href = "/";
    }});

    loadDossier();
  </script>
</body>
</html>"""
