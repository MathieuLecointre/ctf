-- =============================================================================
--  CTF UPJV — Migration V004 (7/12/2026)
--  Corrige deux bugs du classement signalés par Hamza et Mathieu :
--   1. Scores négatifs : le coût d'un indice était retiré même si le défi n'était
--      pas résolu. Désormais, un indice ne coûte que sur un défi RÉSOLU (il réduit
--      la récompense), et le score ne descend jamais sous 0.
--   2. Rangs identiques : RANK() donnait le même rang en cas d'égalité. Désormais
--      ROW_NUMBER() : rang unique ; à score égal, passe devant celui qui a atteint
--      ce score en premier, puis le compte le plus ancien.
--  Aucune donnée n'est modifiée : seuls une fonction et 3 vues sont remplacées
--  (mêmes colonnes, mêmes types, droits conservés).
--
--  À appliquer sur une base DÉJÀ initialisée :
--    docker compose exec -T db psql -U postgres -d ctf < database/migrations/V004__classement_scores.sql
-- =============================================================================
BEGIN;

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

CREATE OR REPLACE VIEW v_score_joueur AS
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

CREATE OR REPLACE VIEW v_scoreboard AS
SELECT ROW_NUMBER() OVER (ORDER BY s.score DESC, s.derniere_validation ASC NULLS LAST,
                                   u.date_inscription ASC, s.id_utilisateur ASC) AS rang,
       s.id_utilisateur, s.pseudo, s.score, s.nb_resolus,
       (SELECT COUNT(*) FROM challenge WHERE est_actif)                       AS nb_defis_total,
       s.derniere_validation
FROM v_score_joueur s
JOIN utilisateur u ON u.id_utilisateur = s.id_utilisateur
WHERE NOT s.est_banni;

CREATE OR REPLACE VIEW v_scoreboard_semaine AS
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

COMMIT;
