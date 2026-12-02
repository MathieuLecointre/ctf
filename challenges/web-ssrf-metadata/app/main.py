import ipaddress
import socket
from contextlib import asynccontextmanager
from urllib.parse import urlsplit

from fastapi import FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import HTMLResponse, JSONResponse
from pydantic import BaseModel, Field

from app.metadata import query_metadata, start_internal_metadata_server

# Table de résolution DNS interne simulée (100 % en mémoire)
INTERNAL_DNS = {
    "metadata.internal": "169.254.169.254",
}

# Blocklist volontairement naïve sur la chaîne brute de l'URL
NAIVE_BLOCKLIST = (
    "localhost",
    "127.0.0.1",
    "0.0.0.0",
    "169.254.169.254",
)

MAX_BODY_CHARS = 4096


@asynccontextmanager
async def lifespan(app: FastAPI):
    start_internal_metadata_server()
    yield


app = FastAPI(
    title="LinkPreview",
    docs_url=None,
    redoc_url=None,
    openapi_url=None,
    lifespan=lifespan,
)


class PreviewRequest(BaseModel):
    url: str = Field(..., min_length=1, max_length=2048)


@app.exception_handler(RequestValidationError)
async def validation_exception_handler(request: Request, exc: RequestValidationError):
    return JSONResponse(status_code=400, content={"error": "Requête invalide"})


@app.exception_handler(Exception)
async def generic_exception_handler(request: Request, exc: Exception):
    return JSONResponse(status_code=500, content={"error": "Erreur interne du serveur"})


@app.get("/health")
def healthcheck():
    return {"status": "ok"}


def _resolve_ipv4(hostname: str) -> ipaddress.IPv4Address | None:
    """
    Normalise un nom d'hôte ou une notation IPv4 alternative
    (décimale, hexadécimale, octale, forme courte) en IPv4Address.
    """
    if not hostname:
        return None

    clean_host = hostname.strip("[]").lower()

    if clean_host in INTERNAL_DNS:
        return ipaddress.IPv4Address(INTERNAL_DNS[clean_host])

    try:
        packed = socket.inet_aton(clean_host)
        return ipaddress.IPv4Address(packed)
    except OSError:
        return None


@app.post("/api/preview")
def preview_url(payload: PreviewRequest):
    raw_url = payload.url.strip()

    try:
        parsed = urlsplit(raw_url)
    except ValueError:
        return JSONResponse(status_code=400, content={"error": "URL invalide"})

    scheme = (parsed.scheme or "").lower()
    if scheme not in ("http", "https"):
        return JSONResponse(
            status_code=400,
            content={"error": "Schéma non autorisé : seuls http et https sont acceptés"},
        )

    if not parsed.hostname:
        return JSONResponse(status_code=400, content={"error": "Nom d'hôte manquant"})

    # Filtre anti-SSRF naïf (insensible à la casse sur l'URL brute)
    lowered_url = raw_url.lower()
    for blocked in NAIVE_BLOCKLIST:
        if blocked in lowered_url:
            return JSONResponse(status_code=400, content={"error": "Adresse interdite"})

    # Normalisation et résolution sécurisée (aucun appel réseau réel)
    resolved_ip = _resolve_ipv4(parsed.hostname)

    if resolved_ip is not None:
        if str(resolved_ip) == "169.254.169.254":
            if parsed.port not in (None, 80, 443):
                return JSONResponse(
                    status_code=502,
                    content={"error": "Service injoignable sur ce port"},
                )
            status_code, content_type, body = query_metadata(parsed.path or "/")
            return {
                "status_code": status_code,
                "content_type": content_type,
                "body": body[:MAX_BODY_CHARS],
            }

        if resolved_ip.is_loopback or resolved_ip.is_unspecified or resolved_ip.is_private or resolved_ip.is_link_local:
            return JSONResponse(status_code=400, content={"error": "Adresse interdite"})

    # Tout hôte externe (ex: example.com, IP publique) ne sort jamais sur Internet
    return JSONResponse(
        status_code=502,
        content={"error": "Réseau externe indisponible depuis cet environnement"},
    )


@app.get("/", response_class=HTMLResponse)
def index():
    return HTMLResponse(content=_INDEX_HTML)


_INDEX_HTML = """<!DOCTYPE html>
<html lang="fr">
<head>
  <meta charset="UTF-8" />
  <meta name="viewport" content="width=device-width, initial-scale=1.0" />
  <title>LinkPreview — Générateur d'aperçu de liens</title>
  <style>
    * { box-sizing: border-box; }
    body {
      margin: 0;
      font-family: -apple-system, BlinkMacSystemFont, "Segoe UI", Roboto, sans-serif;
      background-color: #0f172a;
      color: #f8fafc;
      min-height: 100vh;
      display: flex;
      flex-direction: column;
    }
    header {
      background-color: #1e293b;
      border-bottom: 1px solid #334155;
      padding: 18px 32px;
      display: flex;
      align-items: center;
      justify-content: space-between;
    }
    .brand {
      font-size: 1.25rem;
      font-weight: 800;
      letter-spacing: -0.02em;
      color: #38bdf8;
    }
    .brand span { color: #f8fafc; }
    .env-tag {
      font-size: 0.75rem;
      color: #94a3b8;
      background: #0f172a;
      border: 1px solid #334155;
      padding: 4px 10px;
      border-radius: 999px;
    }
    main {
      flex: 1;
      max-width: 780px;
      width: 100%;
      margin: 48px auto;
      padding: 0 20px;
    }
    .card {
      background-color: #1e293b;
      border: 1px solid #334155;
      border-radius: 12px;
      padding: 28px;
      box-shadow: 0 10px 25px rgba(0, 0, 0, 0.25);
    }
    h1 {
      margin: 0 0 8px 0;
      font-size: 1.5rem;
      color: #f8fafc;
    }
    .subtitle {
      margin: 0 0 24px 0;
      color: #94a3b8;
      font-size: 0.95rem;
      line-height: 1.5;
    }
    .input-group {
      display: flex;
      gap: 12px;
      flex-wrap: wrap;
    }
    input[type="text"] {
      flex: 1;
      min-width: 240px;
      padding: 12px 14px;
      border-radius: 8px;
      border: 1px solid #475569;
      background-color: #0f172a;
      color: #f8fafc;
      font-size: 0.95rem;
      font-family: ui-monospace, SFMono-Regular, Menlo, Monaco, Consolas, monospace;
    }
    input[type="text"]:focus {
      outline: none;
      border-color: #38bdf8;
    }
    button {
      padding: 12px 22px;
      border-radius: 8px;
      border: none;
      background-color: #0284c7;
      color: #ffffff;
      font-weight: 700;
      font-size: 0.95rem;
      cursor: pointer;
    }
    button:hover { background-color: #0369a1; }
    button:disabled { opacity: 0.6; cursor: not-allowed; }
    .result-box {
      margin-top: 24px;
      background-color: #0f172a;
      border: 1px solid #334155;
      border-radius: 8px;
      padding: 16px;
      display: none;
    }
    .result-meta {
      display: flex;
      gap: 16px;
      font-size: 0.8rem;
      color: #94a3b8;
      margin-bottom: 10px;
      font-family: monospace;
    }
    pre {
      margin: 0;
      white-space: pre-wrap;
      word-break: break-word;
      font-size: 0.85rem;
      color: #e2e8f0;
      font-family: ui-monospace, SFMono-Regular, Menlo, Monaco, Consolas, monospace;
    }
    .err { color: #f87171; }
    footer {
      text-align: center;
      padding: 20px;
      font-size: 0.8rem;
      color: #64748b;
    }
  </style>
</head>
<body>
  <!-- Hébergé sur notre instance cloud -->
  <header>
    <div class="brand">Link<span>Preview</span></div>
    <div class="env-tag">Hébergé sur notre instance cloud</div>
  </header>
  <main>
    <div class="card">
      <h1>Aperçu instantané de lien web</h1>
      <p class="subtitle">
        Collez une URL HTTP ou HTTPS pour inspecter ses en-têtes et récupérer un extrait du contenu côté serveur.
      </p>
      <form id="preview-form" class="input-group">
        <input
          id="url-input"
          type="text"
          placeholder="https://example.com/"
          value="https://example.com/"
          required
        />
        <button id="submit-btn" type="submit">Générer l'aperçu</button>
      </form>

      <div id="result-box" class="result-box">
        <div id="result-meta" class="result-meta"></div>
        <pre id="result-body"></pre>
      </div>
    </div>
  </main>
  <footer>
    LinkPreview v1.0 &bull; Service interne de prévisualisation
  </footer>
  <script>
    const form = document.getElementById("preview-form");
    const urlInput = document.getElementById("url-input");
    const submitBtn = document.getElementById("submit-btn");
    const resultBox = document.getElementById("result-box");
    const resultMeta = document.getElementById("result-meta");
    const resultBody = document.getElementById("result-body");

    form.addEventListener("submit", async (e) => {
      e.preventDefault();
      submitBtn.disabled = true;
      resultBox.style.display = "block";
      resultMeta.textContent = "Récupération en cours...";
      resultBody.className = "";
      resultBody.textContent = "";

      try {
        const res = await fetch("/api/preview", {
          method: "POST",
          headers: { "Content-Type": "application/json" },
          body: JSON.stringify({ url: urlInput.value })
        });
        const data = await res.json();
        if (!res.ok) {
          resultMeta.textContent = "Erreur HTTP " + res.status;
          resultBody.className = "err";
          resultBody.textContent = data.error || JSON.stringify(data, null, 2);
        } else {
          resultMeta.textContent = "Statut: " + data.status_code + " | Content-Type: " + data.content_type;
          resultBody.textContent = data.body;
        }
      } catch (err) {
        resultMeta.textContent = "Erreur réseau";
        resultBody.className = "err";
        resultBody.textContent = "Impossible de joindre l'API.";
      } finally {
        submitBtn.disabled = false;
      }
    });
  </script>
</body>
</html>
"""

