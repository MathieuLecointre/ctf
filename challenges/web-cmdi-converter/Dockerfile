FROM python:3.12-slim

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1

WORKDIR /app

# Création d'un groupe et d'un utilisateur système sans privilèges (appuser)
RUN addgroup --system appgroup && \
    adduser --system --ingroup appgroup --no-create-home appuser

# Lien symbolique /flag.txt -> /tmp/flag.txt (écrit au runtime par appuser même en read_only=True)
RUN ln -s /tmp/flag.txt /flag.txt

COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt

COPY --chown=appuser:appgroup . .
RUN sed -i 's/\r$//' /app/entrypoint.sh && chmod 755 /app/entrypoint.sh

USER appuser

EXPOSE 8080

CMD ["/app/entrypoint.sh"]
