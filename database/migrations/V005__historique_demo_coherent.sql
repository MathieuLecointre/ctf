-- =============================================================================
--  CTF UPJV — Migration V005 (7/12/2026) : historique de démo cohérent
--  Demande de l'équipe : les scores de démo doivent correspondre aux défis
--  réellement jouables. L'ancien historique avait été généré quand 18 défis étaient
--  actifs : beaucoup de points venaient de défis désactivés depuis (V003), d'où des
--  scores supérieurs au maximum possible et « 0/7 » défis résolus.
--
--  Cette migration régénère l'historique UNIQUEMENT pour les comptes de démo
--  (email en @ctf-upjv.test). Les vrais comptes (ex. Hmz8z) ne sont pas touchés.
--  Elle régénère aussi le défi du jour (J-7 à J+30, défis web) et passe le badge
--  « Expert » à 1000 points (7 défis web = 1100 points au maximum, hors bonus).
--
--  ⚠ Opération sur des données : faire une sauvegarde juste avant.
--  À appliquer (après V003 et V004) :
--    docker compose exec -T db psql -U postgres -d ctf < database/migrations/V005__historique_demo_coherent.sql
-- =============================================================================
\set ON_ERROR_STOP on
BEGIN;

UPDATE badge SET description = 'Atteindre 1000 points', seuil_points = 1000 WHERE nom_badge = 'Expert';

-- =============================================================================
--  BLOC « HISTORIQUE DE DÉMO » — identique dans init/05_seed.sql et migrations/V005.
--  Ne concerne QUE les comptes de démo (email en @ctf-upjv.test, rôle joueur) :
--  les vrais comptes ne sont jamais touchés. Rejouable sans risque.
--  Historique généré UNIQUEMENT sur les défis web actifs (les 7 jouables en V1),
--  sans indice ni ajustement : le score = la somme des points gagnés sur ces défis
--  (barème + bonus First Blood + bonus du défi du jour).
-- =============================================================================
SELECT setseed(0.42);

CREATE TEMP TABLE t_demo AS
SELECT id_utilisateur, pseudo FROM utilisateur
WHERE role = 'joueur' AND email LIKE '%@ctf-upjv.test';

-- 1. On repart d'un historique de démo vide
DELETE FROM obtention_badge  WHERE id_utilisateur IN (SELECT id_utilisateur FROM t_demo);
DELETE FROM indice_debloque  WHERE id_utilisateur IN (SELECT id_utilisateur FROM t_demo);
DELETE FROM ajustement_score WHERE id_utilisateur IN (SELECT id_utilisateur FROM t_demo);
DELETE FROM soumission       WHERE id_utilisateur IN (SELECT id_utilisateur FROM t_demo);
DELETE FROM instance         WHERE id_utilisateur IN (SELECT id_utilisateur FROM t_demo);
-- le bot de démo est débanni le temps de régénérer ses tentatives (rebanni à la fin)
UPDATE utilisateur SET est_banni = false, date_bannissement = NULL, motif_bannissement = NULL
WHERE pseudo = 'h4x0r_bot' AND id_utilisateur IN (SELECT id_utilisateur FROM t_demo);

-- 2. Défi du jour : rotation sur les défis web, de J-7 à J+30 (couvre la semaine de l'oral)
DELETE FROM defi_du_jour WHERE date_jour >= (now() AT TIME ZONE 'Europe/Paris')::date - 7;
INSERT INTO defi_du_jour (date_jour, id_challenge, bonus_points)
SELECT (now() AT TIME ZONE 'Europe/Paris')::date + k,
       (SELECT id_challenge FROM challenge WHERE type_acces = 'web' AND est_actif
        ORDER BY id_challenge OFFSET ((k + 70) % (SELECT count(*) FROM challenge WHERE type_acces = 'web' AND est_actif)) LIMIT 1),
       40
FROM generate_series(-7, 30) k;
UPDATE defi_du_jour SET id_challenge = (SELECT id_challenge FROM challenge WHERE image_docker = 'ctf/web-sqli-blind:1.0')
WHERE date_jour = (now() AT TIME ZONE 'Europe/Paris')::date;

-- 3. Parties jouées sur les 30 derniers jours (défis web actifs uniquement)
CREATE TEMP TABLE t_demo_evt (id_u INT, id_c INT, lancement TIMESTAMPTZ, duree INT, resolu BOOLEAN,
                              validation TIMESTAMPTZ, nb_faux INT);
DO $$
DECLARE
    u RECORD; c RECORD;
    v_nb INT; v_niveau FLOAT; v_lanc TIMESTAMPTZ; v_resolu BOOLEAN; v_delai INT;
BEGIN
    FOR u IN SELECT id_utilisateur, pseudo FROM t_demo
             WHERE pseudo NOT IN ('h4x0r_bot', 'h4x0r_alt', 'speedrunner', 'newbie_ctf')
             ORDER BY id_utilisateur
    LOOP
        v_niveau := CASE WHEN u.pseudo IN ('OxDEADBEEF', 'Ghost_Protocol', 'CyberNinja') THEN 0.95
                         ELSE 0.30 + random() * 0.55 END;
        v_nb := CASE WHEN v_niveau > 0.9 THEN 6 + floor(random() * 2)::INT     -- les meilleurs tentent 6 ou 7 défis
                     ELSE floor(random() * 6)::INT END;                          -- les autres de 0 à 5
        FOR c IN SELECT id_challenge, difficulte, duree_instance_min FROM challenge
                 WHERE type_acces = 'web' AND est_actif ORDER BY random() LIMIT v_nb
        LOOP
            v_lanc   := now() - (random() * 29 + 0.2) * interval '1 day';
            v_resolu := random() < v_niveau * (1.20 - c.difficulte * 0.10);
            v_delai  := 3 + floor(random() * (c.duree_instance_min - 4))::INT;
            INSERT INTO t_demo_evt VALUES (u.id_utilisateur, c.id_challenge, v_lanc, c.duree_instance_min, v_resolu,
                                           CASE WHEN v_resolu THEN v_lanc + v_delai * interval '1 minute' END,
                                           floor(random() * 4)::INT);
        END LOOP;
    END LOOP;
END $$;

INSERT INTO instance (id_utilisateur, id_challenge, container_id, url_cible, port, statut,
                      date_lancement, date_expiration, date_fin)
SELECT e.id_u, e.id_c,
       encode(sha256(convert_to(e.id_u || '-' || e.id_c || '-' || e.lancement, 'UTF8')), 'hex'),
       'https://chal-' || e.id_u || '.ctf.local', 31000 + e.id_u,
       CASE WHEN e.resolu THEN 'arretee' ELSE 'expiree' END,
       e.lancement, e.lancement + e.duree * interval '1 minute',
       CASE WHEN e.resolu THEN e.validation ELSE e.lancement + e.duree * interval '1 minute' END
FROM t_demo_evt e ORDER BY e.lancement;

CREATE TEMP TABLE t_demo_sub (id_u INT, id_c INT, d TIMESTAMPTZ, ok BOOLEAN, flag TEXT, ip INET);
INSERT INTO t_demo_sub
SELECT e.id_u, e.id_c, e.lancement + (k * 2 + 1) * interval '1 minute', false,
       'CTF{essai_' || k || '_' || substr(md5(random()::text), 1, 6) || '}',
       ('10.8.0.' || (e.id_u + 10))::inet
FROM t_demo_evt e CROSS JOIN LATERAL generate_series(1, e.nb_faux) k
WHERE e.nb_faux > 0 AND (NOT e.resolu OR e.lancement + (k * 2 + 1) * interval '1 minute' < e.validation);
INSERT INTO t_demo_sub
SELECT e.id_u, e.id_c, e.validation, true, NULL, ('10.8.0.' || (e.id_u + 10))::inet
FROM t_demo_evt e WHERE e.resolu;

-- Scénario de démo n°1 : brute-force (h4x0r_bot, 45 flags faux en ~90 secondes)
INSERT INTO instance (id_utilisateur, id_challenge, container_id, url_cible, port, statut, date_lancement, date_expiration, date_fin)
SELECT d.id_utilisateur, c.id_challenge, encode(sha256('bot'::bytea), 'hex'), 'https://chal-' || d.id_utilisateur || '.ctf.local', 31028,
       'arretee', now() - interval '2 days', now() - interval '2 days' + interval '60 minutes', now() - interval '2 days' + interval '10 minutes'
FROM t_demo d, challenge c WHERE d.pseudo = 'h4x0r_bot' AND c.image_docker = 'ctf/web-sqli-blind:1.0';
INSERT INTO t_demo_sub
SELECT d.id_utilisateur, c.id_challenge, now() - interval '2 days' + interval '5 minutes' + k * interval '2 seconds',
       false, 'CTF{' || lpad(k::text, 4, '0') || '}', '203.0.113.66'::inet
FROM t_demo d, challenge c, generate_series(1, 45) k
WHERE d.pseudo = 'h4x0r_bot' AND c.image_docker = 'ctf/web-sqli-blind:1.0';

-- Scénario de démo n°2 : multi-comptes (h4x0r_alt utilise la même IP que le bot)
INSERT INTO t_demo_sub
SELECT d.id_utilisateur, c.id_challenge, now() - interval '1 day' + k * interval '30 seconds',
       false, 'CTF{admin' || k || '}', '203.0.113.66'::inet
FROM t_demo d, challenge c, generate_series(1, 3) k
WHERE d.pseudo = 'h4x0r_alt' AND c.image_docker = 'ctf/web-idor-profile:1.0';

-- Scénario de démo n°3 : résolution suspecte (défi de difficulté 3 validé en 25 secondes)
INSERT INTO instance (id_utilisateur, id_challenge, container_id, url_cible, port, statut, date_lancement, date_expiration, date_fin)
SELECT d.id_utilisateur, c.id_challenge, encode(sha256('speed'::bytea), 'hex'), 'https://chal-' || d.id_utilisateur || '.ctf.local', 31027,
       'arretee', now() - interval '3 hours', now() - interval '2 hours', now() - interval '3 hours' + interval '25 seconds'
FROM t_demo d, challenge c WHERE d.pseudo = 'speedrunner' AND c.image_docker = 'ctf/web-sqli-blind:1.0';
INSERT INTO t_demo_sub
SELECT d.id_utilisateur, c.id_challenge, now() - interval '3 hours' + interval '25 seconds', true, NULL, '10.8.0.200'::inet
FROM t_demo d, challenge c WHERE d.pseudo = 'speedrunner' AND c.image_docker = 'ctf/web-sqli-blind:1.0';

-- 4. Insertion chronologique (le trigger calcule les points, le First Blood, le bonus et les badges)
INSERT INTO soumission (id_utilisateur, id_challenge, flag_soumis, est_valide, date_soumission, adresse_ip)
SELECT id_u, id_c, flag, ok, d, ip FROM t_demo_sub ORDER BY d;

-- 5. Le bot de démo est (re)banni
UPDATE utilisateur
SET est_banni = true, date_bannissement = now() - interval '1 day',
    motif_bannissement = 'Brute-force sur la validation des flags (45 tentatives en 90 s)'
WHERE pseudo = 'h4x0r_bot' AND id_utilisateur IN (SELECT id_utilisateur FROM t_demo);

DROP TABLE t_demo_sub; DROP TABLE t_demo_evt; DROP TABLE t_demo;
-- ===================== FIN DU BLOC HISTORIQUE DE DÉMO =====================

-- Contrôle : chaque joueur de démo n'a des points que sur des défis web actifs
SELECT count(*) AS joueurs_de_demo,
       max(nb_resolus) AS max_defis_resolus,
       max(score) AS score_max
FROM v_score_joueur s
WHERE s.id_utilisateur IN (SELECT id_utilisateur FROM utilisateur WHERE email LIKE '%@ctf-upjv.test');

COMMIT;
