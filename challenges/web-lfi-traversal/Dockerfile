FROM python:3.11-slim

WORKDIR /app

ENV PYTHONDONTWRITEBYTECODE=1
ENV PYTHONUNBUFFERED=1

COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt

COPY . .

# Création du flag secret dans /etc/passwd et dans /flag.txt
ARG FLAG="CTF{d1r3ct0ry_tr4v3rs4l_3tc_p4sswd}"
RUN echo "ctf_admin:x:1001:1001:${FLAG}:/home/ctf_admin:/bin/bash" >> /etc/passwd && \
    echo "${FLAG}" > /flag.txt && chmod 444 /flag.txt

EXPOSE 80

CMD ["gunicorn", "-b", "0.0.0.0:80", "app:app", "--workers", "2", "--timeout", "30"]
