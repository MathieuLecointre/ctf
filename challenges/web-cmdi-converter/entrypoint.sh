#!/bin/sh
set -e
DEFAUT='CTF{local_dev_placeholder_flag}'
printf '%s\n' "${FLAG:-$DEFAUT}" > /tmp/flag.txt
exec gunicorn -b 0.0.0.0:8080 app:app --workers 2 --timeout 30
