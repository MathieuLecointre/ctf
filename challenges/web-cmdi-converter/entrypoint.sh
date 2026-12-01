#!/bin/sh
set -e
printf '%s\n' "${FLAG:-CTF{local_dev_placeholder_flag}}" > /tmp/flag.txt
exec gunicorn -b 0.0.0.0:8080 app:app --workers 2 --timeout 30
