-- =============================================================================
--  CTF UPJV — Migration V003 (7/12/2026)
--  Les 5 défis Crypto/Forensic « à fichier » n'ont pas encore de fichier à
--  télécharger (fichier_url mène à une page introuvable), et leurs flags de test
--  sont publics (seed d'un dépôt public). On les désactive pour la V1.
--  Seuls les 7 défis web (conteneurs de la VM2) restent jouables.
--
--  ⚠ À RÉACTIVER AU S6 AVEC DE NOUVEAUX FLAGS (les actuels sont publics dans le seed).
--  Pour les réactiver plus tard : créer les vrais fichiers avec de NOUVEAUX flags,
--  mettre à jour flag_hash et fichier_url (nouvelle migration), puis réactiver
--  (bouton « Réactiver » du back-office ou est_actif = true).
--
--  À appliquer sur une base DÉJÀ initialisée :
--    docker compose exec -T db psql -U postgres -d ctf < database/migrations/V003__desactiver_defis_fichier.sql
-- =============================================================================
BEGIN;
UPDATE challenge SET est_actif = false WHERE type_acces = 'fichier' AND est_actif;
SELECT count(*) FILTER (WHERE est_actif) AS defis_actifs,
       count(*) FILTER (WHERE est_actif AND type_acces = 'web') AS dont_web
  FROM challenge;
COMMIT;
