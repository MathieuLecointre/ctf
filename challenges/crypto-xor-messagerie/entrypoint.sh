#!/bin/sh
set -e
# 1 seul worker : la clé XOR est tirée au démarrage du processus et doit être
# la même pour toutes les requêtes de l'instance (sinon le défi devient insoluble).
exec gunicorn -b 0.0.0.0:8080 app:app --workers 1 --threads 4 --timeout 30
