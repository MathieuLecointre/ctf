-- =============================================================================
--  CTF UPJV — Migration V008 (10/12/2026) : scores toujours « ronds »
--
--  Problème : les défis valent des points ronds (50, 100, 150…), mais le bonus
--  First Blood (+15 %, +10 %, +5 %) donnait des demi-points arrondis :
--  150 × 1,15 = 172,5 → 173. D'où des scores comme 1093 ou 283 au classement.
--
--  Règle désormais :
--    - le bonus First Blood est arrondi au multiple de 5 le plus proche :
--        100 pts → +15 / +10 / +5      150 pts → +25 / +15 / +10
--        50 pts  → +10 / +5  / +5      300 pts → +45 / +30 / +15
--    - les barèmes (points du défi, coût des indices, bonus du défi du jour)
--      doivent être des multiples de 5 (contraintes CHECK).
--    → Un score est TOUJOURS un multiple de 5.
--
--  Ce que fait la migration :
--    1. contrôle que les barèmes existants sont des multiples de 5 (sinon arrêt
--       propre, rien n'est modifié) ;
--    2. ajoute les 3 contraintes CHECK ;
--    3. remplace la fonction du trigger de soumission (nouvel arrondi) ;
--    4. recalcule les points déjà gagnés : arrondi au multiple de 5 le plus
--       proche, ce qui donne exactement le résultat de la nouvelle règle
--       (172,5 → 173 → 175). Le journal des soumissions est immuable : son
--       trigger est désactivé le temps de ce seul UPDATE, dans la transaction ;
--    5. réattribue les badges (les scores ne font que monter de 1 à 2 points).
--
--  Rejouable sans risque. Tout est dans une transaction : en cas d'erreur, rien
--  n'est modifié.
--  À appliquer (APRÈS une sauvegarde) :
--    docker compose exec -T db psql -U postgres -d ctf -v ON_ERROR_STOP=1 < database/migrations/V008__scores_multiples_de_5.sql
-- =============================================================================
BEGIN;

-- 1. Contrôle préalable des barèmes ------------------------------------------
DO $$
DECLARE
    v_liste TEXT;
BEGIN
    SELECT string_agg(format('défi %s (%s pts)', id_challenge, points), ', ')
      INTO v_liste FROM challenge WHERE points % 5 <> 0;
    IF v_liste IS NOT NULL THEN
        RAISE EXCEPTION 'Barème non multiple de 5 : %. Corriger ces défis puis relancer V008.', v_liste;
    END IF;

    SELECT string_agg(format('indice %s du défi %s (%s pts)', ordre, id_challenge, cout_points), ', ')
      INTO v_liste FROM indice WHERE cout_points % 5 <> 0;
    IF v_liste IS NOT NULL THEN
        RAISE EXCEPTION 'Coût d''indice non multiple de 5 : %. Corriger puis relancer V008.', v_liste;
    END IF;

    SELECT string_agg(format('%s (%s pts)', date_jour, bonus_points), ', ')
      INTO v_liste FROM defi_du_jour WHERE bonus_points % 5 <> 0;
    IF v_liste IS NOT NULL THEN
        RAISE EXCEPTION 'Bonus du défi du jour non multiple de 5 : %. Corriger puis relancer V008.', v_liste;
    END IF;
END $$;

-- 2. Contraintes : un barème est toujours un multiple de 5 --------------------
DO $$
BEGIN
    IF NOT EXISTS (SELECT 1 FROM pg_constraint WHERE conname = 'ck_challenge_points_multiple_5') THEN
        ALTER TABLE challenge ADD CONSTRAINT ck_challenge_points_multiple_5 CHECK (points % 5 = 0);
    END IF;
    IF NOT EXISTS (SELECT 1 FROM pg_constraint WHERE conname = 'ck_indice_cout_multiple_5') THEN
        ALTER TABLE indice ADD CONSTRAINT ck_indice_cout_multiple_5 CHECK (cout_points % 5 = 0);
    END IF;
    IF NOT EXISTS (SELECT 1 FROM pg_constraint WHERE conname = 'ck_defi_bonus_multiple_5') THEN
        ALTER TABLE defi_du_jour ADD CONSTRAINT ck_defi_bonus_multiple_5 CHECK (bonus_points % 5 = 0);
    END IF;
END $$;

-- 3. Trigger de soumission : bonus First Blood arrondi au multiple de 5 -------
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

-- 4. Recalcul des points déjà gagnés ------------------------------------------
CREATE TEMP TABLE t_v008 ON COMMIT DROP AS
SELECT id_soumission, id_utilisateur, points_attribues AS avant,
       (ROUND(points_attribues / 5.0) * 5)::INT AS apres
FROM soumission
WHERE est_valide AND points_attribues % 5 <> 0;

ALTER TABLE soumission DISABLE TRIGGER soumission_immuable;
UPDATE soumission s SET points_attribues = t.apres
FROM t_v008 t WHERE t.id_soumission = s.id_soumission;
ALTER TABLE soumission ENABLE TRIGGER soumission_immuable;

-- 5. Badges : les scores n'ont fait que monter, on complète si besoin ----------
DO $$
DECLARE r RECORD;
BEGIN
    FOR r IN SELECT DISTINCT id_utilisateur FROM t_v008 LOOP
        PERFORM fn_attribuer_badges(r.id_utilisateur);
    END LOOP;
END $$;

-- Contrôles ------------------------------------------------------------------
SELECT count(*) AS soumissions_corrigees,
       count(DISTINCT id_utilisateur) AS joueurs_concernes
FROM t_v008;

SELECT count(*) FILTER (WHERE score % 5 <> 0) AS scores_non_ronds,   -- attendu : 0
       count(*) - count(DISTINCT rang)        AS rangs_en_double     -- attendu : 0
FROM v_scoreboard;

SELECT count(*) AS ajustements_non_ronds   -- info : un ajustement manuel d'un admin reste libre
FROM ajustement_score WHERE delta_points % 5 <> 0;

COMMIT;
