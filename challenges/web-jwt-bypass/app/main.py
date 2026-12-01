import base64
import hashlib
import hmac
import json
import os
import secrets
import time
from typing import Dict, Optional

from fastapi import Cookie, FastAPI, Header, HTTPException, Response
from fastapi.responses import HTMLResponse
from pydantic import BaseModel

# Lecture dynamique du flag au démarrage du conteneur
FLAG = os.getenv("FLAG", "CTF{jwt_4lg_n0n3_byp4ss_2026}")

# Secret HMAC généré aléatoirement en mémoire au démarrage
JWT_SECRET = secrets.token_hex(32)

app = FastAPI(
    title="UPJV — Portail Coffre-Fort Administratif",
    description="Application pédagogique sur la validation de jetons JWT.",
    version="1.0.0",
)

# ==============================================================================
# Données en mémoire (aucune écriture disque)
# ==============================================================================

USERS_DB: Dict[str, dict] = {
    "stagiaire@upjv.local": {
        "password": "stagiaire2026",
        "name": "Lucas Bernard",
        "role": "user",
    }
}


class LoginPayload(BaseModel):
    email: str
    password: str


# ==============================================================================
# Utilitaires JWT (Bibliothèque standard Python uniquement)
# ==============================================================================


def _b64url_encode(data: bytes) -> str:
    return base64.urlsafe_b64encode(data).rstrip(b"=").decode("ascii")


def _b64url_decode(segment: str) -> bytes:
    padding = "=" * (-len(segment) % 4)
    return base64.urlsafe_b64decode(segment + padding)


def create_hs256_jwt(payload: dict) -> str:
    header = {"alg": "HS256", "typ": "JWT"}
    header_b64 = _b64url_encode(json.dumps(header, separators=(",", ":")).encode("utf-8"))
    payload_b64 = _b64url_encode(json.dumps(payload, separators=(",", ":")).encode("utf-8"))
    signing_input = f"{header_b64}.{payload_b64}".encode("ascii")
    signature = hmac.new(JWT_SECRET.encode("utf-8"), signing_input, hashlib.sha256).digest()
    return f"{header_b64}.{payload_b64}.{_b64url_encode(signature)}"


def decode_and_verify_jwt(token: str) -> dict:
    """
    Décode et vérifie un jeton JWT.
    Comportement pédagogique : si l'en-tête déclare "alg": "none" (insensible à la casse),
    la vérification de signature est ignorée.
    """
    parts = token.split(".")
    if len(parts) != 3:
        raise HTTPException(status_code=401, detail="Format de jeton JWT invalide.")

    header_b64, payload_b64, signature_b64 = parts

    try:
        header = json.loads(_b64url_decode(header_b64).decode("utf-8"))
        payload = json.loads(_b64url_decode(payload_b64).decode("utf-8"))
    except Exception:
        raise HTTPException(status_code=401, detail="Impossible de décoder le jeton JWT.")

    alg = str(header.get("alg", ""))

    # Validation permissive sur alg=none (insensible à la casse)
    if alg.lower() == "none":
        return payload

    if alg == "HS256":
        signing_input = f"{header_b64}.{payload_b64}".encode("ascii")
        expected_sig = hmac.new(JWT_SECRET.encode("utf-8"), signing_input, hashlib.sha256).digest()
        try:
            provided_sig = _b64url_decode(signature_b64)
        except Exception:
            raise HTTPException(status_code=401, detail="Signature JWT malformée.")

        if not hmac.compare_digest(expected_sig, provided_sig):
            raise HTTPException(status_code=401, detail="Signature JWT invalide.")
        return payload

    raise HTTPException(status_code=401, detail=f"Algorithme JWT non supporté : {alg}")


def extract_token(
    authorization: Optional[str] = None,
    access_token: Optional[str] = None,
) -> str:
    if authorization and authorization.lower().startswith("bearer "):
        return authorization.split(" ", 1)[1].strip()
    if access_token:
        return access_token.strip()
    raise HTTPException(status_code=401, detail="Jeton d'authentification manquant.")


# ==============================================================================
# Endpoints API REST & Healthcheck
# ==============================================================================


@app.get("/health")
def healthcheck():
    """Endpoint léger utilisé pour le healthcheck Docker / Traefik."""
    return {"status": "ok"}


@app.post("/api/v1/login")
def login(payload: LoginPayload, response: Response):
    """Authentifie l'utilisateur et génère un JWT HS256."""
    email = payload.email.strip().lower()
    user = USERS_DB.get(email)
    if not user or user["password"] != payload.password:
        raise HTTPException(status_code=401, detail="Identifiants invalides.")

    jwt_payload = {
        "sub": email,
        "name": user["name"],
        "role": user["role"],
        "iat": int(time.time()),
    }
    token = create_hs256_jwt(jwt_payload)

    # Cookie sans HttpOnly pour faciliter l'inspection en soutenance
    response.set_cookie(
        key="access_token",
        value=token,
        httponly=False,
        samesite="lax",
        path="/",
    )
    return {"access_token": token, "token_type": "bearer"}


@app.post("/api/v1/logout")
def logout(response: Response):
    """Supprime le cookie de session."""
    response.delete_cookie(key="access_token", path="/")
    return {"message": "Déconnexion effectuée"}


@app.get("/api/v1/me")
def get_me(
    authorization: Optional[str] = Header(default=None),
    access_token: Optional[str] = Cookie(default=None),
):
    """Renvoie le payload décodé du JWT courant."""
    token = extract_token(authorization, access_token)
    payload = decode_and_verify_jwt(token)
    return {
        "sub": payload.get("sub"),
        "name": payload.get("name"),
        "role": payload.get("role"),
        "iat": payload.get("iat"),
    }


@app.get("/api/v1/admin/vault")
def get_admin_vault(
    authorization: Optional[str] = Header(default=None),
    access_token: Optional[str] = Cookie(default=None),
):
    """Endpoint protégé nécessitant le rôle 'admin' dans le JWT."""
    token = extract_token(authorization, access_token)
    payload = decode_and_verify_jwt(token)
    role = payload.get("role", "inconnu")

    if role != "admin":
        raise HTTPException(
            status_code=403,
            detail=f"Accès refusé : rôle 'admin' requis (rôle actuel : {role}).",
        )

    return {
        "status": "unlocked",
        "message": "Accès autorisé au Coffre-Fort Administratif.",
        "flag": FLAG,
    }


# ==============================================================================
# Interface Web Intranet (100 % autonome, zéro CDN externe)
# ==============================================================================


@app.get("/", response_class=HTMLResponse)
def index(access_token: Optional[str] = Cookie(default=None)):
    """Sert la page de connexion ou le tableau de bord selon le JWT."""
    if access_token:
        try:
            payload = decode_and_verify_jwt(access_token)
            return HTMLResponse(content=render_dashboard_html(payload))
        except HTTPException:
            pass
    return HTMLResponse(content=render_login_html())


def render_login_html() -> str:
    return """<!DOCTYPE html>
<html lang="fr">
<head>
  <meta charset="UTF-8" />
  <meta name="viewport" content="width=device-width, initial-scale=1.0" />
  <title>UPJV — Portail Coffre-Fort Administratif</title>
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
      max-width: 430px;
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
      line-height: 1.5;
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
    <h1>UPJV — Portail Coffre-Fort Administratif</h1>
  </header>
  <main>
    <div class="card">
      <h2>Authentification SSO interne</h2>
      <div class="demo-box">
        <strong>Compte standard de test :</strong><br />
        Email : <code>stagiaire@upjv.local</code><br />
        Mot de passe : <code>stagiaire2026</code><br />
        Rôle attribué : <code>user</code>
      </div>
      <form id="login-form">
        <div class="field">
          <label for="email">Adresse email universitaire</label>
          <input id="email" type="email" value="stagiaire@upjv.local" required />
        </div>
        <div class="field">
          <label for="password">Mot de passe</label>
          <input id="password" type="password" value="stagiaire2026" required />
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


def render_dashboard_html(payload: dict) -> str:
    sub = payload.get("sub", "inconnu")
    name = payload.get("name", "Utilisateur")
    role = payload.get("role", "user")
    return f"""<!DOCTYPE html>
<html lang="fr">
<head>
  <meta charset="UTF-8" />
  <meta name="viewport" content="width=device-width, initial-scale=1.0" />
  <title>UPJV — Tableau de Bord Coffre-Fort</title>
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
      margin-bottom: 24px;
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
      grid-template-columns: 180px 1fr;
      gap: 12px 20px;
      margin-top: 20px;
    }}
    dt {{
      font-weight: 600;
      color: #475569;
    }}
    dd {{
      margin: 0;
      color: #0f172a;
    }}
    .vault-btn {{
      padding: 10px 18px;
      background-color: #0f2942;
      color: #ffffff;
      border: none;
      border-radius: 6px;
      font-size: 0.95rem;
      font-weight: 600;
      cursor: pointer;
    }}
    .vault-btn:hover {{
      background-color: #1e3a5f;
    }}
    .vault-result {{
      margin-top: 16px;
      padding: 14px;
      border-radius: 6px;
      font-family: monospace;
      font-size: 0.85rem;
      white-space: pre-wrap;
      display: none;
    }}
    .vault-error {{
      background: #fef2f2;
      border: 1px solid #fecaca;
      color: #991b1b;
    }}
    .vault-success {{
      background: #f0fdf4;
      border: 1px solid #bbf7d0;
      color: #166534;
    }}
  </style>
</head>
<body>
  <header>
    <h1>UPJV — Portail Coffre-Fort Administratif</h1>
    <button id="logout-btn" class="logout-btn">Déconnexion</button>
  </header>
  <main>
    <div class="card">
      <div style="display:flex;justify-content:space-between;align-items:center;">
        <h2 style="margin:0;color:#0f2942;">Profil Authentifié (JWT)</h2>
        <span class="badge">Rôle détecté : {role}</span>
      </div>
      <dl>
        <dt>Nom</dt><dd>{name}</dd>
        <dt>Identifiant (sub)</dt><dd>{sub}</dd>
        <dt>Rôle actuel</dt><dd><code>{role}</code></dd>
      </dl>
    </div>

    <div class="card">
      <h2 style="margin-top:0;color:#0f2942;">Coffre-Fort Administrateur</h2>
      <p style="color:#475569;font-size:0.9rem;">
        L'accès aux secrets administratifs est restreint aux détenteurs d'un jeton JWT portant le rôle <code>admin</code>.
      </p>
      <button id="vault-btn" class="vault-btn">Accéder au Coffre Administrateur</button>
      <div id="vault-result" class="vault-result"></div>
    </div>
  </main>
  <script>
    document.getElementById("vault-btn").addEventListener("click", async () => {{
      const resultEl = document.getElementById("vault-result");
      resultEl.style.display = "block";
      resultEl.className = "vault-result";
      resultEl.textContent = "Interrogation de /api/v1/admin/vault...";

      try {{
        const res = await fetch("/api/v1/admin/vault");
        const data = await res.json();
        resultEl.textContent = JSON.stringify(data, null, 2);
        resultEl.classList.add(res.ok ? "vault-success" : "vault-error");
      }} catch (err) {{
        resultEl.textContent = "Erreur réseau lors de l'appel au coffre.";
        resultEl.classList.add("vault-error");
      }}
    }});

    document.getElementById("logout-btn").addEventListener("click", async () => {{
      await fetch("/api/v1/logout", {{ method: "POST" }});
      window.location.href = "/";
    }});
  </script>
</body>
</html>"""
