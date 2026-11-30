FROM python:3.11-slim

WORKDIR /app

ENV PYTHONDONTWRITEBYTECODE=1
ENV PYTHONUNBUFFERED=1

COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt

COPY . .

# Création du flag secret à la racine du système de fichiers
ARG FLAG="CTF{c0mm4nd_1nj3ct10n_3x3c_sh3ll}"
RUN echo "${FLAG}" > /flag.txt && chmod 444 /flag.txt

EXPOSE 80

CMD ["gunicorn", "-b", "0.0.0.0:80", "app:app", "--workers", "2", "--timeout", "30"]
