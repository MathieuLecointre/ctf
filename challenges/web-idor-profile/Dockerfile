# ==========================================
# Prototype pédagogique : ctf/web-idor-profile:1.0
# Conteneurisation non-root, minimaliste, port 8080 (VM 2 gVisor + cap_drop ALL)
# ==========================================
FROM python:3.12-slim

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
