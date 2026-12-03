#!/bin/sh
set -e
python /app/init_db.py
exec gunicorn -b 0.0.0.0:8080 app:app --workers 1 --threads 4 --timeout 30
