-- =============================================================================
--  CTF UPJV — Changer le mot de passe d'un compte (exploitation, VM1)
--  Le mot de passe est passé en variable psql : il n'est JAMAIS écrit dans Git.
--  Il est haché en bcrypt (même format que le backend : $2a$).
--
--  Usage (sur VM1, depuis le dossier du projet) :
--    docker compose exec -T db psql -U postgres -d ctf \
--      -v pseudo=admin -v mdp='UnMotDePasseLongEtUnique' < database/ops/changer_mot_de_passe.sql
--
--  À faire en production pour : admin, SeisSiete (comptes admin du seed).
-- =============================================================================
\set ON_ERROR_STOP on
BEGIN;
UPDATE utilisateur
   SET mot_de_passe_hash = crypt(:'mdp', gen_salt('bf', 10))
 WHERE lower(pseudo) = lower(:'pseudo');
SELECT CASE WHEN count(*) = 1 THEN 'OK : mot de passe changé pour ' || :'pseudo'
            ELSE 'ERREUR : compte introuvable : ' || :'pseudo' END AS resultat
  FROM utilisateur WHERE lower(pseudo) = lower(:'pseudo');
COMMIT;
