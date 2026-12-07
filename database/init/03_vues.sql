-- =============================================================================
--  CTF UPJV — 03_vues.sql
--  Vues SQL : scoreboard, profil, catalogue, analytics admin, anti-triche
--  (CDC §3.3 : "statistiques avancées générées par des vues SQL optimisées")
-- =============================================================================

BEGIN;

-- =============================================================================
-- 1. SCORE ET CLASSEMENTS
-- =============================================================================

-- Score détaillé de chaque joueur (hors admins). Les bannis sont inclus ici
-- pour l'admin ; ils sont filtrés dans les classements.
CREATE VIEW v_score_joueur AS
WITH gains AS (
    SELECT id_utilisateur,
           SUM(points_attribues)  AS points_gagnes,
           COUNT(*)               AS nb_resolus,
           MAX(date_soumission)   AS derniere_validation
    FROM soumission WHERE est_valide
    GROUP BY id_utilisateur
), indices AS (   -- un indice ne coûte que sur un défi résolu : il réduit la récompense
    SELECT d.id_utilisateur, SUM(i.cout_points) AS cout_indices
    FROM indice_debloque d JOIN indice i ON i.id_indice = d.id_indice
    WHERE EXISTS (SELECT 1 FROM soumission s
                  WHERE s.id_utilisateur = d.id_utilisateur
                    AND s.id_challenge = i.id_challenge AND s.est_valide)
    GROUP BY d.id_utilisateur
), ajust AS (
    SELECT id_utilisateur, SUM(delta_points) AS ajustements
    FROM ajustement_score GROUP BY id_utilisateur
)
SELECT u.id_utilisateur,
       u.pseudo,
       u.est_banni,
       COALESCE(g.points_gagnes, 0)                                        AS points_gagnes,
       COALESCE(ix.cout_indices, 0)                                        AS cout_indices,
       COALESCE(a.ajustements, 0)                                          AS ajustements,
       GREATEST(0, COALESCE(g.points_gagnes, 0) - COALESCE(ix.cout_indices, 0)
                                    + COALESCE(a.ajustements, 0))         AS score,   -- jamais négatif
       COALESCE(g.nb_resolus, 0)                                           AS nb_resolus,
       g.derniere_validation
FROM utilisateur u
LEFT JOIN gains   g  ON g.id_utilisateur  = u.id_utilisateur
LEFT JOIN indices ix ON ix.id_utilisateur = u.id_utilisateur
LEFT JOIN ajust   a  ON a.id_utilisateur  = u.id_utilisateur
WHERE u.role = 'joueur';

-- Classement général (page /scoreboard). Un rang UNIQUE par joueur (ROW_NUMBER) :
-- à score égal, passe devant celui qui a atteint ce score en premier (dernière validation
-- la plus ancienne), puis le compte le plus ancien, puis l'identifiant.
CREATE VIEW v_scoreboard AS
SELECT ROW_NUMBER() OVER (ORDER BY s.score DESC, s.derniere_validation ASC NULLS LAST,
                                   u.date_inscription ASC, s.id_utilisateur ASC) AS rang,
       s.id_utilisateur, s.pseudo, s.score, s.nb_resolus,
       (SELECT COUNT(*) FROM challenge WHERE est_actif)                       AS nb_defis_total,
       s.derniere_validation
FROM v_score_joueur s
JOIN utilisateur u ON u.id_utilisateur = s.id_utilisateur
WHERE NOT s.est_banni;

-- Classement de la semaine en cours (page d'accueil), semaine du lundi au dimanche
CREATE VIEW v_scoreboard_semaine AS
SELECT ROW_NUMBER() OVER (ORDER BY SUM(so.points_attribues) DESC, MAX(so.date_soumission) ASC,
                                   u.id_utilisateur ASC) AS rang,
       u.id_utilisateur, u.pseudo,
       SUM(so.points_attribues) AS points_semaine,
       COUNT(*)                 AS nb_resolus_semaine
FROM soumission so
JOIN utilisateur u ON u.id_utilisateur = so.id_utilisateur
WHERE so.est_valide
  AND u.role = 'joueur' AND NOT u.est_banni
  AND so.date_soumission >= date_trunc('week', now())
GROUP BY u.id_utilisateur, u.pseudo;

-- Fil "Live activity" du leaderboard (le backend fait ORDER BY date DESC LIMIT n)
CREATE VIEW v_activite_recente AS
SELECT so.date_soumission, u.id_utilisateur, u.pseudo,
       c.id_challenge, c.titre, cat.nom AS categorie, so.points_attribues
FROM soumission so
JOIN utilisateur u   ON u.id_utilisateur = so.id_utilisateur
JOIN challenge c     ON c.id_challenge = so.id_challenge
JOIN categorie cat   ON cat.id_categorie = c.id_categorie
WHERE so.est_valide AND NOT u.est_banni;

-- =============================================================================
-- 2. CATALOGUE ET PROFIL
-- =============================================================================

-- Statistiques par défi : "% de validations" du catalogue, taux de complétion admin
CREATE VIEW v_stats_challenge AS
WITH tentatives AS (       -- un joueur "a tenté" s'il a lancé une instance ou soumis un flag
    SELECT id_utilisateur, id_challenge FROM instance
    UNION
    SELECT id_utilisateur, id_challenge FROM soumission
)
SELECT c.id_challenge, c.titre, cat.nom AS categorie, c.difficulte, c.points, c.est_actif,
       (SELECT COUNT(*) FROM tentatives t WHERE t.id_challenge = c.id_challenge)              AS nb_joueurs_tentes,
       (SELECT COUNT(*) FROM soumission s WHERE s.id_challenge = c.id_challenge AND s.est_valide) AS nb_resolus,
       (SELECT COUNT(*) FROM soumission s WHERE s.id_challenge = c.id_challenge)              AS nb_soumissions,
       (SELECT COUNT(*) FROM soumission s WHERE s.id_challenge = c.id_challenge AND NOT s.est_valide) AS nb_echecs,
       ROUND(100.0 * (SELECT COUNT(*) FROM soumission s WHERE s.id_challenge = c.id_challenge AND s.est_valide)
             / NULLIF((SELECT COUNT(*) FROM tentatives t WHERE t.id_challenge = c.id_challenge), 0), 1) AS taux_completion_pct
FROM challenge c
JOIN categorie cat ON cat.id_categorie = c.id_categorie;

-- Catalogue joueur (/challenges) : uniquement les défis actifs, sans aucune donnée de flag
CREATE VIEW v_catalogue AS
SELECT c.id_challenge, c.titre, c.description, cat.nom AS categorie, cat.couleur,
       c.difficulte, c.points, c.duree_instance_min, c.type_acces, c.fichier_url,
       a.pseudo AS auteur,
       (SELECT COUNT(*) FROM indice i WHERE i.id_challenge = c.id_challenge) AS nb_indices,
       st.nb_resolus, COALESCE(st.taux_completion_pct, 0) AS taux_completion_pct
FROM challenge c
JOIN categorie cat          ON cat.id_categorie = c.id_categorie
LEFT JOIN utilisateur a     ON a.id_utilisateur = c.id_auteur
JOIN v_stats_challenge st   ON st.id_challenge = c.id_challenge
WHERE c.est_actif;

-- Compétences du profil : % des points d'une catégorie obtenus par le joueur
CREATE VIEW v_competences_joueur AS
WITH total_cat AS (
    SELECT id_categorie, SUM(points) AS points_dispo
    FROM challenge WHERE est_actif GROUP BY id_categorie
), gagne_cat AS (
    SELECT s.id_utilisateur, c.id_categorie, SUM(c.points) AS points_base_gagnes
    FROM soumission s JOIN challenge c ON c.id_challenge = s.id_challenge
    WHERE s.est_valide GROUP BY s.id_utilisateur, c.id_categorie
)
SELECT u.id_utilisateur, u.pseudo, cat.id_categorie, cat.nom AS categorie,
       COALESCE(g.points_base_gagnes, 0) AS points_gagnes,
       t.points_dispo,
       ROUND(100.0 * COALESCE(g.points_base_gagnes, 0) / NULLIF(t.points_dispo, 0), 0) AS competence_pct
FROM utilisateur u
CROSS JOIN categorie cat
JOIN total_cat t       ON t.id_categorie = cat.id_categorie
LEFT JOIN gagne_cat g  ON g.id_utilisateur = u.id_utilisateur AND g.id_categorie = cat.id_categorie
WHERE u.role = 'joueur';

-- Heatmap "Activité" du profil : nombre de soumissions par jour
CREATE VIEW v_activite_journaliere AS
SELECT id_utilisateur,
       (date_soumission AT TIME ZONE 'Europe/Paris')::date AS jour,
       COUNT(*)                         AS nb_soumissions,
       COUNT(*) FILTER (WHERE est_valide) AS nb_validations
FROM soumission
GROUP BY id_utilisateur, (date_soumission AT TIME ZONE 'Europe/Paris')::date;

-- Historique du profil : défis tentés / résolus
CREATE VIEW v_historique_joueur AS
SELECT s.id_utilisateur, c.id_challenge, c.titre, cat.nom AS categorie, c.points,
       BOOL_OR(s.est_valide)                                   AS est_resolu,
       COUNT(*)                                                AS nb_tentatives,
       MIN(s.date_soumission)                                  AS premiere_tentative,
       MAX(s.date_soumission) FILTER (WHERE s.est_valide)      AS date_resolution,
       COALESCE(MAX(s.points_attribues), 0)                    AS points_obtenus
FROM soumission s
JOIN challenge c   ON c.id_challenge = s.id_challenge
JOIN categorie cat ON cat.id_categorie = c.id_categorie
GROUP BY s.id_utilisateur, c.id_challenge, c.titre, cat.nom, c.points;

-- =============================================================================
-- 3. ANALYTICS ADMIN (CDC §3.3)
-- =============================================================================

-- Temps de résolution : entre le 1er lancement d'instance et la validation du flag
CREATE VIEW v_temps_resolution AS
SELECT s.id_soumission, s.id_utilisateur, u.pseudo, s.id_challenge, c.titre, c.difficulte,
       i.premier_lancement,
       s.date_soumission AS date_validation,
       s.date_soumission - i.premier_lancement AS duree_resolution
FROM soumission s
JOIN utilisateur u ON u.id_utilisateur = s.id_utilisateur
JOIN challenge c   ON c.id_challenge = s.id_challenge
JOIN LATERAL (
    SELECT MIN(ins.date_lancement) AS premier_lancement
    FROM instance ins
    WHERE ins.id_utilisateur = s.id_utilisateur
      AND ins.id_challenge   = s.id_challenge
      AND ins.date_lancement <= s.date_soumission
) i ON i.premier_lancement IS NOT NULL
WHERE s.est_valide;

CREATE VIEW v_temps_moyen_resolution AS
SELECT id_challenge, titre, difficulte,
       COUNT(*)                                                          AS nb_resolutions,
       date_trunc('second', AVG(duree_resolution))                        AS temps_moyen,
       date_trunc('second', percentile_cont(0.5) WITHIN GROUP (ORDER BY duree_resolution)) AS temps_median,
       date_trunc('second', MIN(duree_resolution))                        AS temps_min
FROM v_temps_resolution
GROUP BY id_challenge, titre, difficulte;

-- Monitoring : instances actives (CDC "nombre de conteneurs actifs en temps réel")
CREATE VIEW v_instances_actives AS
SELECT i.id_instance, i.statut, u.pseudo, c.titre, i.container_id, i.url_cible,
       i.date_lancement, i.date_expiration,
       GREATEST(i.date_expiration - now(), interval '0') AS temps_restant,
       c.ram_max_mo, c.cpu_max
FROM instance i
JOIN utilisateur u ON u.id_utilisateur = i.id_utilisateur
JOIN challenge c   ON c.id_challenge = i.id_challenge
WHERE i.statut IN ('creation', 'en_ligne');

-- Indicateurs globaux du tableau de bord admin (1 ligne)
CREATE VIEW v_kpi_plateforme AS
SELECT (SELECT COUNT(*) FROM utilisateur WHERE role = 'joueur')                         AS nb_joueurs,
       (SELECT COUNT(*) FROM utilisateur WHERE est_banni)                               AS nb_bannis,
       (SELECT COUNT(*) FROM challenge WHERE est_actif)                                 AS nb_defis_actifs,
       (SELECT COUNT(*) FROM instance WHERE statut IN ('creation', 'en_ligne'))         AS nb_instances_actives,
       (SELECT COALESCE(SUM(c.ram_max_mo), 0) FROM instance i JOIN challenge c USING (id_challenge)
         WHERE i.statut IN ('creation', 'en_ligne'))                                    AS ram_reservee_mo,
       (SELECT COUNT(*) FROM soumission WHERE est_valide)                               AS nb_flags_valides,
       (SELECT COUNT(*) FROM soumission WHERE date_soumission >= now() - interval '24 hours') AS nb_soumissions_24h;

-- =============================================================================
-- 4. DÉTECTION D'ANOMALIES / ANTI-TRICHE (CDC §3.3)
-- =============================================================================

-- Brute-force : nombre de flags faux envoyés dans une fenêtre glissante de 60 s
CREATE VIEW v_detection_bruteforce AS
WITH fenetres AS (
    SELECT s.id_utilisateur, s.id_challenge, s.date_soumission, s.adresse_ip,
           COUNT(*) OVER (PARTITION BY s.id_utilisateur
                          ORDER BY s.date_soumission
                          RANGE BETWEEN interval '60 seconds' PRECEDING AND CURRENT ROW) AS echecs_60s
    FROM soumission s
    WHERE NOT s.est_valide
)
SELECT f.id_utilisateur, u.pseudo, u.est_banni,
       MAX(f.echecs_60s)               AS pic_echecs_par_minute,
       COUNT(*)                        AS total_echecs,
       COUNT(DISTINCT f.id_challenge)  AS nb_defis_vises,
       COUNT(DISTINCT f.adresse_ip)    AS nb_ip,
       MIN(f.date_soumission)          AS premiere_tentative,
       MAX(f.date_soumission)          AS derniere_tentative,
       CASE WHEN MAX(f.echecs_60s) >= 20 THEN 'CRITIQUE'
            WHEN MAX(f.echecs_60s) >= 10 THEN 'SUSPECT'
            ELSE 'NORMAL' END          AS niveau_alerte
FROM fenetres f
JOIN utilisateur u ON u.id_utilisateur = f.id_utilisateur
GROUP BY f.id_utilisateur, u.pseudo, u.est_banni;

-- Résolutions anormalement rapides (flag probablement copié) : < 60 s sur un défi de difficulté >= 3
CREATE VIEW v_resolutions_suspectes AS
SELECT id_soumission, id_utilisateur, pseudo, id_challenge, titre, difficulte,
       premier_lancement, date_validation, duree_resolution
FROM v_temps_resolution
WHERE difficulte >= 3 AND duree_resolution < interval '60 seconds';

-- Comptes multiples : plusieurs comptes ayant soumis depuis la même adresse IP
CREATE VIEW v_ip_partagees AS
SELECT s.adresse_ip,
       COUNT(DISTINCT s.id_utilisateur)                          AS nb_comptes,
       STRING_AGG(DISTINCT u.pseudo, ', ' ORDER BY u.pseudo)     AS pseudos,
       MAX(s.date_soumission)                                    AS derniere_activite
FROM soumission s
JOIN utilisateur u ON u.id_utilisateur = s.id_utilisateur
WHERE s.adresse_ip IS NOT NULL
GROUP BY s.adresse_ip
HAVING COUNT(DISTINCT s.id_utilisateur) > 1;

COMMIT;
