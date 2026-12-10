-- =============================================================================
--  CTF UPJV — Migration V006 (10/12/2026)
--  Deux nouveaux défis jouables dans des catégories jusqu'ici vides :
--    20 · Crypto   · « Messagerie chiffrée de l'ENT — Clé réutilisée »   (2/5, 100 pts)
--    21 · Forensic · « Fuite de données sur l'ENT — Analyse de journaux » (3/5, 150 pts)
--  Ils fonctionnent comme les défis web : un conteneur par joueur sur la VM2
--  (gVisor, lecture seule, non-root), flag DYNAMIQUE (HMAC calculé par l'API,
--  rien n'est stocké en base). Les anciens défis Crypto/Forensic « à fichier »
--  restent désactivés (V003) : leurs flags sont publics.
--
--  Les identifiants sont FIXES (20 et 21) car ils doivent correspondre aux clés
--  de orchestrator/challenges.yml. La migration échoue proprement si ces
--  identifiants sont déjà pris par un autre défi, et ne fait rien si elle a
--  déjà été appliquée (rejouable sans risque).
--
--  Script d'initialisation (base neuve) : même contenu que migrations/V006__defis_crypto_forensic.sql.
--  Sur une base DÉJÀ initialisée, appliquer la migration :
--    docker compose exec -T db psql -U postgres -d ctf -v ON_ERROR_STOP=1 < database/migrations/V006__defis_crypto_forensic.sql
-- =============================================================================
BEGIN;

DO $$
BEGIN
    IF EXISTS (SELECT 1 FROM challenge
               WHERE (id_challenge = 20 AND titre <> 'Messagerie chiffrée de l''ENT — Clé réutilisée')
                  OR (id_challenge = 21 AND titre <> 'Fuite de données sur l''ENT — Analyse de journaux')) THEN
        RAISE EXCEPTION 'Les identifiants 20/21 sont déjà utilisés par d''autres défis : adapter la migration ET orchestrator/challenges.yml';
    END IF;
END $$;

INSERT INTO challenge (id_challenge, titre, description, id_categorie, id_auteur, difficulte, points,
                       type_flag, flag_hash, image_docker, type_acces, fichier_url,
                       port_interne, duree_instance_min, ram_max_mo, cpu_max, est_actif)
OVERRIDING SYSTEM VALUE
SELECT d.id, d.titre, d.descr, c.id_categorie,
       (SELECT id_utilisateur FROM utilisateur WHERE pseudo = 'admin'),
       d.diff, d.pts, 'dynamique', NULL, d.image, 'web', NULL, 8080, 45, 128, 0.50, true
FROM (VALUES
  (20, 'Messagerie chiffrée de l''ENT — Clé réutilisée', 'Crypto', 2, 100, 'ctf/crypto-xor-messagerie:1.0',
   'La messagerie « sécurisée » de l''ENT protège les messages avec un chiffrement maison ultra-rapide. Un message confidentiel du doyen a été intercepté : retrouvez son contenu.'),
  (21, 'Fuite de données sur l''ENT — Analyse de journaux', 'Forensic', 3, 150, 'ctf/forensic-logs-ent:1.0',
   'Le pare-feu a signalé un trafic anormal vers l''ENT. Analysez le journal d''accès du serveur web, identifiez l''attaquant et reconstituez les données qu''il a exfiltrées.')
) AS d(id, titre, cat, diff, pts, image, descr)
JOIN categorie c ON c.nom = d.cat
WHERE NOT EXISTS (SELECT 1 FROM challenge x WHERE x.id_challenge = d.id);

-- La séquence d'identité doit repartir après les identifiants fixés à la main
SELECT setval(pg_get_serial_sequence('challenge', 'id_challenge'),
              (SELECT max(id_challenge) FROM challenge));

-- Indices (coût : 10 % puis 20 % des points, comme les autres défis)
INSERT INTO indice (id_challenge, ordre, contenu, cout_points)
SELECT v.id, v.ordre, v.contenu, v.cout
FROM (VALUES
  (20, 1, 'Chiffrez deux fois le même message : que remarquez-vous ? La clé ne change jamais.', 10),
  (20, 2, 'XOR est réversible : clair XOR chiffré = clé. Faites chiffrer un texte que vous connaissez, aussi long que le message du doyen.', 20),
  (21, 1, 'Commencez par l''adresse IP qui enchaîne les erreurs 404, puis regardez ce qu''elle fait ensuite.', 15),
  (21, 2, 'Les données sortent par petits morceaux dans un paramètre d''URL : remettez-les dans l''ordre du paramètre n, puis décodez (Base64, alphabet « URL safe »).', 30)
) AS v(id, ordre, contenu, cout)
WHERE EXISTS (SELECT 1 FROM challenge c WHERE c.id_challenge = v.id)
  AND NOT EXISTS (SELECT 1 FROM indice i WHERE i.id_challenge = v.id AND i.ordre = v.ordre);

-- Contrôle : 9 défis actifs, tous en conteneur ; les deux nouveaux visibles
SELECT c.id_challenge, cat.nom AS categorie, c.titre, c.points, c.type_flag, c.est_actif
FROM challenge c JOIN categorie cat USING (id_categorie)
WHERE c.id_challenge IN (20, 21) ORDER BY 1;
SELECT count(*) FILTER (WHERE est_actif) AS defis_actifs,
       count(*) FILTER (WHERE est_actif AND type_acces = 'web') AS dont_conteneurs
FROM challenge;

COMMIT;
