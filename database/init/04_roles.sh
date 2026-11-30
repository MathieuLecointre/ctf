#!/bin/bash
# =============================================================================
#  CTF UPJV — 04_roles.sh
#  Rôles PostgreSQL à moindre privilège (exécuté par docker-entrypoint-initdb.d)
#    - ctf_app      : utilisé par le backend FastAPI (DATABASE_URL). Pas superutilisateur,
#                     pas de DELETE sur l'historique (soumissions, ajustements, instances).
#    - ctf_readonly : utilisé par Grafana, lecture des VUES uniquement
#                     (aucun accès aux hash de mots de passe ni aux hash de flags).
#  Les mots de passe viennent du fichier .env (JAMAIS dans Git) :
#    CTF_APP_PASSWORD, CTF_READONLY_PASSWORD
# =============================================================================
set -euo pipefail

: "${CTF_APP_PASSWORD:?Variable CTF_APP_PASSWORD manquante dans le .env}"
: "${CTF_READONLY_PASSWORD:?Variable CTF_READONLY_PASSWORD manquante dans le .env}"

psql -v ON_ERROR_STOP=1 \
     --username "$POSTGRES_USER" --dbname "$POSTGRES_DB" \
     -v db="$POSTGRES_DB" \
     -v app_pwd="$CTF_APP_PASSWORD" \
     -v ro_pwd="$CTF_READONLY_PASSWORD" <<'EOSQL'

-- Personne ne crée d'objets dans le schéma public à part le propriétaire
REVOKE CREATE ON SCHEMA public FROM PUBLIC;
REVOKE ALL ON DATABASE :"db" FROM PUBLIC;

-- ---------------------------------------------------------------- ctf_app
CREATE ROLE ctf_app LOGIN PASSWORD :'app_pwd' NOSUPERUSER NOCREATEDB NOCREATEROLE CONNECTION LIMIT 50;
GRANT CONNECT ON DATABASE :"db" TO ctf_app;
GRANT USAGE ON SCHEMA public TO ctf_app;

GRANT SELECT, INSERT, UPDATE ON ALL TABLES IN SCHEMA public TO ctf_app;
GRANT DELETE ON challenge, indice, defi_du_jour, indice_debloque, obtention_badge TO ctf_app;
-- Historique : aucune suppression possible depuis l'application
REVOKE DELETE ON soumission, ajustement_score, instance, utilisateur FROM ctf_app;
GRANT USAGE ON ALL SEQUENCES IN SCHEMA public TO ctf_app;
GRANT EXECUTE ON ALL FUNCTIONS IN SCHEMA public TO ctf_app;

-- ----------------------------------------------------------- ctf_readonly
CREATE ROLE ctf_readonly LOGIN PASSWORD :'ro_pwd' NOSUPERUSER NOCREATEDB NOCREATEROLE CONNECTION LIMIT 5;
GRANT CONNECT ON DATABASE :"db" TO ctf_readonly;
GRANT USAGE ON SCHEMA public TO ctf_readonly;
GRANT SELECT ON
    v_scoreboard, v_scoreboard_semaine, v_activite_recente, v_stats_challenge,
    v_temps_moyen_resolution, v_instances_actives, v_kpi_plateforme,
    v_detection_bruteforce, v_resolutions_suspectes, v_ip_partagees,
    v_activite_journaliere
TO ctf_readonly;                       -- vues uniquement : aucune table, donc aucun hash visible
ALTER ROLE ctf_readonly SET default_transaction_read_only = on;
EOSQL

echo "[04_roles] Rôles ctf_app et ctf_readonly créés."
