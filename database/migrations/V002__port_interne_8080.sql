-- =============================================================================
--  CTF UPJV — Migration V002 (2/12/2026)
--  Les 7 défis web tournent désormais en non-root sur le port 8080 (PR #7).
--  À appliquer sur une base DÉJÀ initialisée (sur une base neuve, init/ est déjà à jour) :
--    docker compose exec -T db psql -U postgres -d ctf < database/migrations/V002__port_interne_8080.sql
-- =============================================================================
BEGIN;
ALTER TABLE challenge ALTER COLUMN port_interne SET DEFAULT 8080;
UPDATE challenge SET port_interne = 8080 WHERE type_acces = 'web' AND port_interne <> 8080;
COMMIT;
