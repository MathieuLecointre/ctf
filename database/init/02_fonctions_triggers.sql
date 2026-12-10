-- =============================================================================
--  CTF UPJV — 02_fonctions_triggers.sql
--  Règles métier garanties par la base de données elle-même
-- =============================================================================

BEGIN;

-- -----------------------------------------------------------------------------
-- fn_score_joueur : score total d'un joueur (jamais négatif)
--   = points gagnés - coût des indices des défis RÉSOLUS + ajustements admin
-- -----------------------------------------------------------------------------
CREATE OR REPLACE FUNCTION fn_score_joueur(p_id_utilisateur INT)
RETURNS INT
LANGUAGE sql STABLE AS $$
    -- Le coût d'un indice n'est retiré que si le défi a été résolu (il réduit la récompense),
    -- et le score ne descend jamais sous 0.
    SELECT GREATEST(0,
        COALESCE((SELECT SUM(s.points_attribues) FROM soumission s
                  WHERE s.id_utilisateur = p_id_utilisateur AND s.est_valide), 0)
      - COALESCE((SELECT SUM(i.cout_points) FROM indice_debloque d
                  JOIN indice i ON i.id_indice = d.id_indice
                  WHERE d.id_utilisateur = p_id_utilisateur
                    AND EXISTS (SELECT 1 FROM soumission s
                                WHERE s.id_utilisateur = d.id_utilisateur
                                  AND s.id_challenge = i.id_challenge AND s.est_valide)), 0)
      + COALESCE((SELECT SUM(a.delta_points) FROM ajustement_score a
                  WHERE a.id_utilisateur = p_id_utilisateur), 0))::INT
$$;

-- -----------------------------------------------------------------------------
-- fn_attribuer_badges : débloque automatiquement les badges atteints
--   badge global (id_categorie NULL)  -> seuil sur le score total
--   badge de catégorie                -> seuil sur les points gagnés dans la catégorie
-- -----------------------------------------------------------------------------
CREATE OR REPLACE FUNCTION fn_attribuer_badges(p_id_utilisateur INT, p_date TIMESTAMPTZ DEFAULT now())
RETURNS INT
LANGUAGE plpgsql AS $$
DECLARE
    v_score INT := fn_score_joueur(p_id_utilisateur);
    v_nb    INT;
BEGIN
    INSERT INTO obtention_badge (id_utilisateur, id_badge, date_obtention)
    SELECT p_id_utilisateur, b.id_badge, p_date
    FROM badge b
    WHERE (b.id_categorie IS NULL AND v_score >= b.seuil_points)
       OR (b.id_categorie IS NOT NULL AND b.seuil_points <= (
              SELECT COALESCE(SUM(s.points_attribues), 0)
              FROM soumission s JOIN challenge c ON c.id_challenge = s.id_challenge
              WHERE s.id_utilisateur = p_id_utilisateur AND s.est_valide
                AND c.id_categorie = b.id_categorie))
    ON CONFLICT (id_utilisateur, id_badge) DO NOTHING;
    GET DIAGNOSTICS v_nb = ROW_COUNT;
    RETURN v_nb;   -- nombre de nouveaux badges (utile pour une notification côté backend)
END;
$$;

-- -----------------------------------------------------------------------------
-- TRIGGER AVANT INSERTION D'UNE SOUMISSION
--   1. refuse si le joueur est banni ou si le défi est désactivé
--   2. si le flag est valide : calcule points_attribues
--        - bonus First Blood : 1er +15 %, 2e +10 %, 3e +5 % (CDC §3.2),
--          arrondi au multiple de 5 le plus proche (150 pts → +25 / +15 / +10)
--        - bonus "défi du jour" si validé le jour où le défi est mis en avant
--      un verrou par défi évite que deux validations simultanées aient le même rang
-- -----------------------------------------------------------------------------
CREATE OR REPLACE FUNCTION trg_soumission_avant_insert()
RETURNS TRIGGER
LANGUAGE plpgsql AS $$
DECLARE
    v_banni   BOOLEAN;
    v_actif   BOOLEAN;
    v_points  INT;
    v_rang    INT;
    v_bonus_pct INT;
    v_bonus_jour INT;
BEGIN
    SELECT est_banni INTO v_banni FROM utilisateur WHERE id_utilisateur = NEW.id_utilisateur;
    IF v_banni THEN
        RAISE EXCEPTION 'Utilisateur % banni : soumission refusée', NEW.id_utilisateur
              USING ERRCODE = 'P0001', HINT = 'joueur_banni';
    END IF;

    SELECT est_actif, points INTO v_actif, v_points FROM challenge WHERE id_challenge = NEW.id_challenge;
    IF NOT v_actif THEN
        RAISE EXCEPTION 'Défi % désactivé : soumission refusée', NEW.id_challenge
              USING ERRCODE = 'P0001', HINT = 'defi_inactif';
    END IF;

    IF NEW.est_valide THEN
        PERFORM pg_advisory_xact_lock(4242, NEW.id_challenge);

        SELECT COUNT(*) INTO v_rang
        FROM soumission
        WHERE id_challenge = NEW.id_challenge AND est_valide
          AND date_soumission <= NEW.date_soumission;

        v_bonus_pct := CASE v_rang WHEN 0 THEN 15 WHEN 1 THEN 10 WHEN 2 THEN 5 ELSE 0 END;

        SELECT COALESCE(MAX(bonus_points), 0) INTO v_bonus_jour
        FROM defi_du_jour
        WHERE id_challenge = NEW.id_challenge
          AND date_jour = (NEW.date_soumission AT TIME ZONE 'Europe/Paris')::date;

        -- bonus First Blood arrondi au multiple de 5 le plus proche (V008)
        NEW.points_attribues := v_points
                              + ROUND(v_points * v_bonus_pct / 500.0)::INT * 5
                              + v_bonus_jour;
        NEW.flag_soumis := NULL;            -- un flag correct n'est jamais conservé
    ELSE
        NEW.points_attribues := 0;
    END IF;
    RETURN NEW;
END;
$$;

CREATE TRIGGER soumission_avant_insert
    BEFORE INSERT ON soumission
    FOR EACH ROW EXECUTE FUNCTION trg_soumission_avant_insert();

-- Une soumission est un journal : on interdit sa modification
CREATE OR REPLACE FUNCTION trg_interdire_modification()
RETURNS TRIGGER
LANGUAGE plpgsql AS $$
BEGIN
    RAISE EXCEPTION 'La table % est un journal : modification interdite', TG_TABLE_NAME
          USING ERRCODE = 'P0001', HINT = 'journal_immuable';
END;
$$;

CREATE TRIGGER soumission_immuable
    BEFORE UPDATE ON soumission
    FOR EACH ROW EXECUTE FUNCTION trg_interdire_modification();

CREATE TRIGGER ajustement_immuable
    BEFORE UPDATE ON ajustement_score
    FOR EACH ROW EXECUTE FUNCTION trg_interdire_modification();

-- -----------------------------------------------------------------------------
-- TRIGGER APRÈS soumission valide ou ajustement : attribution des badges
-- -----------------------------------------------------------------------------
CREATE OR REPLACE FUNCTION trg_badges_apres_soumission()
RETURNS TRIGGER
LANGUAGE plpgsql AS $$
BEGIN
    IF NEW.est_valide THEN
        PERFORM fn_attribuer_badges(NEW.id_utilisateur, NEW.date_soumission);
    END IF;
    RETURN NULL;
END;
$$;

CREATE TRIGGER soumission_badges
    AFTER INSERT ON soumission
    FOR EACH ROW EXECUTE FUNCTION trg_badges_apres_soumission();

CREATE OR REPLACE FUNCTION trg_badges_apres_ajustement()
RETURNS TRIGGER
LANGUAGE plpgsql AS $$
BEGIN
    PERFORM fn_attribuer_badges(NEW.id_utilisateur, NEW.date_ajustement);
    RETURN NULL;
END;
$$;

CREATE TRIGGER ajustement_badges
    AFTER INSERT ON ajustement_score
    FOR EACH ROW EXECUTE FUNCTION trg_badges_apres_ajustement();

-- -----------------------------------------------------------------------------
-- TRIGGER : seul un administrateur peut ajuster un score
-- -----------------------------------------------------------------------------
CREATE OR REPLACE FUNCTION trg_ajustement_verif_admin()
RETURNS TRIGGER
LANGUAGE plpgsql AS $$
BEGIN
    IF NOT EXISTS (SELECT 1 FROM utilisateur WHERE id_utilisateur = NEW.id_admin AND role = 'admin') THEN
        RAISE EXCEPTION 'L''utilisateur % n''est pas administrateur', NEW.id_admin
              USING ERRCODE = 'P0001', HINT = 'admin_requis';
    END IF;
    RETURN NEW;
END;
$$;

CREATE TRIGGER ajustement_verif_admin
    BEFORE INSERT ON ajustement_score
    FOR EACH ROW EXECUTE FUNCTION trg_ajustement_verif_admin();

-- -----------------------------------------------------------------------------
-- TRIGGER : date_modification automatique sur CHALLENGE
-- -----------------------------------------------------------------------------
CREATE OR REPLACE FUNCTION trg_challenge_date_modif()
RETURNS TRIGGER
LANGUAGE plpgsql AS $$
BEGIN
    NEW.date_modification := now();
    RETURN NEW;
END;
$$;

CREATE TRIGGER challenge_date_modif
    BEFORE UPDATE ON challenge
    FOR EACH ROW EXECUTE FUNCTION trg_challenge_date_modif();

-- -----------------------------------------------------------------------------
-- TRIGGER AVANT création / réactivation d'une INSTANCE
--   - au plus 2 instances actives par joueur (règle validée par Ethan et Hamza)
--   - refus si le joueur est banni ou si le défi est désactivé
--   un verrou par joueur évite que deux clics simultanés dépassent le quota
-- -----------------------------------------------------------------------------
CREATE OR REPLACE FUNCTION trg_instance_quota()
RETURNS TRIGGER
LANGUAGE plpgsql AS $$
DECLARE
    c_max_instances CONSTANT INT := 2;
    v_actives INT;
BEGIN
    IF NEW.statut NOT IN ('creation', 'en_ligne') THEN
        RETURN NEW;
    END IF;
    IF TG_OP = 'UPDATE' AND OLD.statut IN ('creation', 'en_ligne') THEN
        RETURN NEW;                     -- simple passage creation -> en_ligne : déjà compté
    END IF;

    IF EXISTS (SELECT 1 FROM utilisateur WHERE id_utilisateur = NEW.id_utilisateur AND est_banni) THEN
        RAISE EXCEPTION 'Utilisateur % banni : lancement refusé', NEW.id_utilisateur
              USING ERRCODE = 'P0001', HINT = 'joueur_banni';
    END IF;
    IF NOT EXISTS (SELECT 1 FROM challenge WHERE id_challenge = NEW.id_challenge AND est_actif) THEN
        RAISE EXCEPTION 'Défi % désactivé : lancement refusé', NEW.id_challenge
              USING ERRCODE = 'P0001', HINT = 'defi_inactif';
    END IF;
    IF NOT EXISTS (SELECT 1 FROM challenge WHERE id_challenge = NEW.id_challenge AND type_acces = 'web') THEN
        RAISE EXCEPTION 'Le défi % ne se joue pas dans un conteneur : lancement refusé', NEW.id_challenge
              USING ERRCODE = 'P0001', HINT = 'pas_de_conteneur';
    END IF;

    PERFORM pg_advisory_xact_lock(4243, NEW.id_utilisateur);
    SELECT COUNT(*) INTO v_actives
    FROM instance
    WHERE id_utilisateur = NEW.id_utilisateur
      AND statut IN ('creation', 'en_ligne')
      AND id_instance IS DISTINCT FROM NEW.id_instance;

    IF v_actives >= c_max_instances THEN
        RAISE EXCEPTION 'Quota atteint : % instances actives maximum par joueur', c_max_instances
              USING ERRCODE = 'P0001', HINT = 'quota_instances';
    END IF;
    RETURN NEW;
END;
$$;

CREATE TRIGGER instance_quota
    BEFORE INSERT OR UPDATE OF statut ON instance
    FOR EACH ROW EXECUTE FUNCTION trg_instance_quota();

-- -----------------------------------------------------------------------------
-- fn_expirer_instances : appelée périodiquement par le backend (ou pg_cron).
-- Passe en 'expiree' les instances dont le timeout est dépassé et renvoie
-- les container_id à détruire côté Docker.
-- -----------------------------------------------------------------------------
CREATE OR REPLACE FUNCTION fn_expirer_instances()
RETURNS TABLE (id_instance BIGINT, container_id VARCHAR)
LANGUAGE sql AS $$
    UPDATE instance i
       SET statut = 'expiree', date_fin = now()
     WHERE i.statut IN ('creation', 'en_ligne')
       AND i.date_expiration < now()
    RETURNING i.id_instance, i.container_id
$$;

COMMIT;
