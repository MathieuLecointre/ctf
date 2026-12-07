#!/usr/bin/env bash
# =============================================================================
#  CTF UPJV — Changer le mot de passe d'un compte (exploitation, VM1)
#  Le mot de passe est SAISI au clavier sans être affiché (read -s) :
#  il n'apparaît ni dans la ligne de commande, ni dans /var/log/auth.log (sudo),
#  ni dans l'historique du shell, ni dans la liste des processus (ps).
#  Il est envoyé à psql par l'entrée standard, puis haché en bcrypt par PostgreSQL.
#
#  Usage (sur VM1, depuis le dossier du projet) :
#    ./database/ops/changer_mot_de_passe.sh admin
#    ./database/ops/changer_mot_de_passe.sh SeisSiete
#  Variable facultative : PSQL_CMD (par défaut : docker compose exec -T db psql -U postgres -d ctf)
# =============================================================================
set -euo pipefail

PSEUDO="${1:?Usage : $0 <pseudo>}"
PSQL_CMD="${PSQL_CMD:-docker compose exec -T db psql -U postgres -d ctf}"
SQL_FILE="$(dirname "$0")/changer_mot_de_passe.sql"

read -rsp "Nouveau mot de passe pour ${PSEUDO} : " MDP; echo
read -rsp "Confirmer le mot de passe : " MDP2; echo
if [ "$MDP" != "$MDP2" ]; then echo "Erreur : les deux saisies sont différentes." >&2; exit 1; fi
if [ "${#MDP}" -lt 12 ]; then echo "Erreur : 12 caractères minimum." >&2; exit 1; fi

# Échappement pour une chaîne psql entre apostrophes : \ -> \\ et ' -> ''
echapper() { local s=${1//\\/\\\\}; printf '%s' "${s//\'/\'\'}"; }

{
  printf "\\\\set pseudo '%s'\n" "$(echapper "$PSEUDO")"
  printf "\\\\set mdp '%s'\n"    "$(echapper "$MDP")"
  cat "$SQL_FILE"
} | $PSQL_CMD -q

unset MDP MDP2
