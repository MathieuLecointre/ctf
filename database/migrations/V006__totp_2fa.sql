-- =============================================================================
--  CTF UPJV — Migration V006 (10/12/2026) : Double authentification TOTP (2FA)
--  Ajoute le support de la 2FA TOTP (RFC 6238, Google Authenticator / 2FAS) :
--    - utilisateur.totp_secret_chiffre : secret Base32 chiffré côté API (Fernet)
--    - utilisateur.totp_actif          : indique si la 2FA est active sur le compte
--    - contrainte ck_utilisateur_totp  : impossible d'activer sans secret chiffré
--
--  Migration idempotente (sans perte de données).
--  À appliquer sur la base existante :
--    docker compose exec -T db psql -U postgres -d ctf < database/migrations/V006__totp_2fa.sql
-- =============================================================================
\set ON_ERROR_STOP on
BEGIN;

ALTER TABLE utilisateur
    ADD COLUMN IF NOT EXISTS totp_secret_chiffre VARCHAR(255),
    ADD COLUMN IF NOT EXISTS totp_actif          BOOLEAN NOT NULL DEFAULT false;

DO $$
BEGIN
    IF NOT EXISTS (
        SELECT 1 FROM pg_constraint WHERE conname = 'ck_utilisateur_totp'
    ) THEN
        ALTER TABLE utilisateur
            ADD CONSTRAINT ck_utilisateur_totp
            CHECK (NOT totp_actif OR totp_secret_chiffre IS NOT NULL);
    END IF;
END $$;

COMMIT;
