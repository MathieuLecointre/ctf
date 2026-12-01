#!/bin/sh
set -e
python -c "import app; app.init_db()"
exec gunicorn -b 0.0.0.0:8080 app:app --workers 1 --threads 4 --timeout 30
