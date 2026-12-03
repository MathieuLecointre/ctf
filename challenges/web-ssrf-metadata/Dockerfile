# ==========================================
# Défi CTF : ctf/web-ssrf-metadata:1.0
# VM 2 (gVisor) : Non-root (UID fixe), read-only compatible, port 8080
# ==========================================
FROM python:3.12-slim AS builder

WORKDIR /build

COPY requirements.txt .
RUN pip install --no-cache-dir --prefix=/install -r requirements.txt

FROM python:3.12-slim

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1

WORKDIR /app

# Création d'un groupe et d'un utilisateur système non-root avec UID fixe
RUN addgroup --system --gid 10001 appgroup && \
    adduser --system --uid 10001 --ingroup appgroup --no-create-home appuser

# Copie des dépendances Python pré-compilées
COPY --from=builder /install /usr/local

# Copie du code applicatif
COPY --chown=appuser:appgroup app/ ./app/

USER appuser

EXPOSE 8080

CMD ["uvicorn", "app.main:app", "--host", "0.0.0.0", "--port", "8080"]

