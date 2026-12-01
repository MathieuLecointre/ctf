# ==============================================================================
# Dockerfile API FastAPI (VM 1) — Non-root, Proxy Traefik
# Contexte de build attendu : ./backend (ex: docker build -t ctf/api:1.0 backend/)
# ==============================================================================
FROM python:3.12-slim

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PYTHONPATH=/app

WORKDIR /app

# Création d'un groupe et d'un utilisateur système sans privilèges (appuser)
RUN addgroup --system appgroup && \
    adduser --system --ingroup appgroup --no-create-home appuser

# Installation des dépendances Python
COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt

# Copie du code backend dans /app/backend pour préserver l'import `backend.*`
COPY --chown=appuser:appgroup . ./backend/

# Passage en utilisateur non-root
USER appuser

EXPOSE 8000

CMD ["uvicorn", "backend.main:app", "--host", "0.0.0.0", "--port", "8000", "--proxy-headers", "--forwarded-allow-ips=172.20.0.250"]
