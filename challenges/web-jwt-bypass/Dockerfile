# ==========================================
# Défi CTF : ctf/web-jwt-bypass:1.0
# VM 2 (gVisor) : Non-root, read-only compatible, port 8080
# ==========================================
FROM python:3.11-slim

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1

WORKDIR /app

# Création d'un groupe et d'un utilisateur système sans privilèges (appuser)
RUN addgroup --system appgroup && \
    adduser --system --ingroup appgroup --no-create-home appuser

# Installation des dépendances sans cache
COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt

# Copie du code applicatif avec attribution des droits à appuser
COPY --chown=appuser:appgroup app/ ./app/

# Bascule sur l'utilisateur non-root avant le lancement
USER appuser

EXPOSE 8080

CMD ["uvicorn", "app.main:app", "--host", "0.0.0.0", "--port", "8080"]
