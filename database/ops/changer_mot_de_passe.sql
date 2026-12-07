-- =============================================================================
--  CTF UPJV — Changer le mot de passe d'un compte (exploitation, VM1)
--  NE PAS lancer ce fichier à la main avec -v mdp=... : le mot de passe finirait
--  dans /var/log/auth.log (sudo), l'historique du shell et la liste des processus.
--  Utiliser le script changer_mot_de_passe.sh, qui le saisit sans l'afficher
--  et fournit les variables :pseudo et :mdp à ce fichier par l'entrée standard.
--  Hachage bcrypt (même format que le backend : $2a$).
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
