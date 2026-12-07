-- =============================================================================
--  CTF UPJV — 05_seed.sql : données de test (CDC §5.1 "Seed SQL")
--  Faux utilisateurs, challenges, historique réaliste de scores, cas de triche
--  pour la démo. Toutes les dates sont RELATIVES à now() : le classement de la
--  semaine et le monitoring restent cohérents le jour de la soutenance.
--  Génération déterministe (setseed) : même résultat à chaque réinitialisation.
--
--  DÉFIS : 7 défis web conteneurisés (flag dynamique), seuls actifs en V1.
--  Désactivés en V1 mais gardant leur historique : 6 défis Crypto/Forensic à fichier
--  (fichiers pas encore créés) et 6 défis Réseau/Système (V2, OpenVPN).
--  COMPTES DE TEST — mot de passe commun : Password123!
--     admin (admin) / SeisSiete (admin, auteur de défis) / darkhack3r (joueur des maquettes)
--  NE JAMAIS charger ce fichier en production.
-- =============================================================================

BEGIN;

SELECT setseed(0.42);

-- -----------------------------------------------------------------------------
-- Catégories (D1 : les 5 du cahier des charges)
-- -----------------------------------------------------------------------------
INSERT INTO categorie (nom, couleur, icone) VALUES
    ('Web',      '#7ec8ff', 'globe'),
    ('Réseau',   '#2ecc71', 'wifi'),
    ('Crypto',   '#b36bff', 'key'),
    ('Système',  '#ff3e3e', 'terminal'),
    ('Forensic', '#ffcc00', 'fingerprint');

-- -----------------------------------------------------------------------------
-- Utilisateurs (hash bcrypt généré par pgcrypto, compatible avec passlib/bcrypt)
-- -----------------------------------------------------------------------------
CREATE TEMP TABLE t_mdp AS SELECT crypt('Password123!', gen_salt('bf', 10)) AS h;

INSERT INTO utilisateur (pseudo, email, mot_de_passe_hash, role, date_inscription, bio)
SELECT v.pseudo, lower(v.pseudo) || '@ctf-upjv.test', (SELECT h FROM t_mdp), v.role,
       now() - (v.anciennete_j || ' days')::interval, v.bio
FROM (VALUES
    ('admin',          'admin',  120, 'Compte administrateur de la plateforme'),
    ('SeisSiete',      'admin',  110, 'Auteur de défis'),
    ('darkhack3r',     'joueur',  90, 'Passionné de cybersécurité, spécialisé en Forensic et Web. Étudiant à l''UPJV.'),
    ('OxDEADBEEF',     'joueur', 100, NULL), ('Ghost_Protocol', 'joueur', 95, NULL),
    ('CyberNinja',     'joueur',  88, NULL), ('System_Failure', 'joueur', 80, NULL),
    ('Null_Pointer',   'joueur',  75, NULL), ('OxROOT',         'joueur', 70, NULL),
    ('N3o',            'joueur',  66, NULL), ('ByteBandit',     'joueur', 60, NULL),
    ('Kernel_Panic',   'joueur',  58, NULL), ('St4ckSm4sh',     'joueur', 55, NULL),
    ('PacketSniffer',  'joueur',  50, NULL), ('RootKitty',      'joueur', 48, NULL),
    ('XOR_Queen',      'joueur',  45, NULL), ('Shell_Shock',    'joueur', 40, NULL),
    ('HexDumper',      'joueur',  38, NULL), ('Buff3r_0v3rfl0w','joueur', 35, NULL),
    ('CipherPunk',     'joueur',  30, NULL), ('L0gicB0mb',      'joueur', 28, NULL),
    ('Phr34k',         'joueur',  25, NULL), ('BlueTeamer',     'joueur', 20, NULL),
    ('Zer0Day',        'joueur',  18, NULL), ('Script_Kiddie',  'joueur', 15, NULL),
    ('newbie_ctf',     'joueur',   5, NULL), ('speedrunner',    'joueur', 12, NULL),
    ('h4x0r_bot',      'joueur',  10, NULL), ('h4x0r_alt',      'joueur',  9, NULL)
) AS v(pseudo, role, anciennete_j, bio);

UPDATE utilisateur SET github_url = 'https://github.com/darkhack3r', discord_pseudo = 'darkhack3r'
WHERE pseudo = 'darkhack3r';

-- -----------------------------------------------------------------------------
-- Challenges. Flags de test EN CLAIR uniquement ici (base de test) :
-- ils sont stockés sous forme de hash SHA-256 dans la table.
-- Barème (D3) : difficulté 1->50, 2->100, 3->150, 4->200, 5->300
-- -----------------------------------------------------------------------------
CREATE TEMP TABLE t_defis (titre TEXT, cat TEXT, diff INT, flag TEXT, image TEXT, port INT, duree INT, actif BOOLEAN, descr TEXT);
INSERT INTO t_defis VALUES
 -- ===== Les 5 VRAIS défis du dépôt (dossier challenges/), titres alignés sur le front de Mathieu
 ('SQL Injection — Blind (Booléenne & Temporelle)', 'Web', 3, 'CTF{bl1nd_sql1_b00l34n_3xf1ltr4t10n}', 'ctf/web-sqli-blind:1.0', 8080, 60, true,
  'Une interface d''authentification filtre mal le paramètre username. Par injection SQL aveugle (booléenne ou temporelle), extrayez le mot de passe de l''administrateur stocké dans la table secret_vault.'),
 ('XSS Stockée — Bot Modérateur & Vol de Cookie', 'Web', 2, 'CTF{st0r3d_xss_c00k13_h1j4ck_succ3ss}', 'ctf/web-xss-stored:1.0', 8080, 45, true,
  'Le module de commentaires de l''intranet étudiant est lu par un bot modérateur. Construisez un payload capable d''exfiltrer son cookie ADMIN_TOKEN.'),
 ('Command Injection — Convertisseur d''Images', 'Web', 3, 'CTF{c0mm4nd_1nj3ct10n_3x3c_sh3ll}', 'ctf/web-cmdi-converter:1.0', 8080, 60, true,
  'Un service de conversion d''images appelle un binaire système sans assainir les noms de fichiers. Injectez une commande pour lire /flag.txt.'),
 ('Path Traversal / LFI — Inclusion de Fichiers', 'Web', 3, 'CTF{d1r3ct0ry_tr4v3rs4l_3tc_p4sswd}', 'ctf/web-lfi-traversal:1.0', 8080, 45, true,
  'Un point de téléchargement de documents prend un chemin de fichier en paramètre. Remontez l''arborescence pour lire les fichiers sensibles du serveur.'),
 ('IDOR — API REST Étudiante Non Protégée', 'Web', 1, 'CTF{1d0r_br0k3n_0bj3ct_l3v3l_4uth_2026}', 'ctf/web-idor-profile:1.0', 8080, 30, true,
  'L''API du portail étudiant expose les dossiers des inscrits via des identifiants séquentiels. Accédez au dossier confidentiel du doyen.'),
 -- ===== Les 2 défis web développés par Mathieu (SSRF, JWT) : actifs, comme les 5 autres
 ('SSRF — Générateur PDF & Métadonnées Cloud', 'Web', 4, 'CTF{ssrf_cl0ud_m3t4d4t4_l34k_v1}', 'ctf/web-ssrf-metadata:1.0', 8080, 60, true,
  'Un générateur de vignettes PDF convertit une URL fournie par l''utilisateur. Contournez le filtre d''adresses privées et interrogez le service de métadonnées interne.'),
 ('JWT Algorithm Confusion (RS256 → HS256)', 'Web', 5, 'CTF{jwt_k3y_c0nfus10n_rs4_h5256}', 'ctf/web-jwt-bypass:1.0', 8080, 90, true,
  'Les sessions sont signées en RS256. Exploitez la confusion d''algorithme pour forger un jeton administrateur valide.'),
 -- ===== Défis non web. Le flag ci-dessous n'est utilisé (haché) que pour Crypto et Forensic ; pour les défis web il est indicatif (flag dynamique).
 ('Wireshark basique',         'Réseau',   1, 'CTF{p4ck3ts_d0nt_l13}',         'ctf/net-pcap-basique:1.0',  21,   30, true, 'Analysez la capture réseau et retrouvez le mot de passe FTP.'),
 ('ARP Spoofing',              'Réseau',   3, 'CTF{m4n_1n_th3_m1ddl3}',        'ctf/net-arp-spoof:1.0',     22,   60, true, 'Interceptez les échanges entre deux machines du réseau isolé.'),
 ('DNS Exfiltration',          'Réseau',   4, 'CTF{dns_1s_4_c0v3rt_ch4nn3l}',  'ctf/net-dns-exfil:1.0',     53,   90, true, 'Des données sortent du réseau... par des requêtes DNS.'),
 ('Encodage ASCII',            'Crypto',   1, 'CTF{4sc11_1s_n0t_crypt0}',      'ctf/crypto-ascii:1.0',      1337, 30, true, 'Ce message n''est pas chiffré, juste encodé. Plusieurs fois.'),
 ('César et Vigenère',         'Crypto',   2, 'CTF{cl4ss1c_c1ph3rs}',          'ctf/crypto-vigenere:1.0',   1337, 45, true, 'Deux chiffrements classiques, une seule clé à retrouver.'),
 ('RSA petit exposant',        'Crypto',   5, 'CTF{e_3qu4ls_thr33_1s_b4d}',    'ctf/crypto-rsa-e3:1.0',     1337, 120, true, 'e = 3 et pas de padding : que pourrait-il mal se passer ?'),
 ('Kill Chain medium',         'Système',  3, 'CTF{fr0m_us3r_t0_r00t}',        'ctf/sys-killchain:1.0',     22,   90, true, 'Obtenez un shell utilisateur, puis élevez vos privilèges jusqu''à root.'),
 ('SUID mal configuré',        'Système',  2, 'CTF{su1d_b1n4ry_pwn3d}',        'ctf/sys-suid:1.0',          22,   45, true, 'Un binaire SUID traîne sur le système. Exploitez-le.'),
 ('Buffer Overflow',           'Système',  5, 'CTF{st4ck_sm4sh1ng_d3t3ct3d}',  'ctf/sys-bof:1.0',           1337, 120, true, 'Le programme copie votre entrée sans vérifier sa taille.'),
 ('Forensic Basics',           'Forensic', 1, 'CTF{m3t4d4t4_t3lls_4ll}',       'ctf/for-exif:1.0',          22,   30, true, 'Une simple photo... et beaucoup de métadonnées.'),
 ('Dump mémoire',              'Forensic', 4, 'CTF{v0l4t1l1ty_m4st3r}',        'ctf/for-memdump:1.0',       22,   90, true, 'Analysez ce dump RAM pour retrouver le processus malveillant.');

-- Règles V1 (validées par Mathieu et Hamza le 30/11) :
--   Web              -> conteneur HTTPS via Traefik, flag DYNAMIQUE (HMAC calculé par l'API sur VM1, rien en base)
--   Crypto, Forensic -> pas de conteneur, fichier à télécharger, flag STATIQUE (hash SHA-256)
--   Réseau, Système  -> nécessitent OpenVPN : désactivés en V1 (est_actif = false en fin de script)
INSERT INTO challenge (titre, description, id_categorie, id_auteur, difficulte, points, type_flag, flag_hash,
                       image_docker, type_acces, fichier_url, port_interne, duree_instance_min, est_actif, date_creation)
SELECT d.titre, d.descr, c.id_categorie,
       (SELECT id_utilisateur FROM utilisateur WHERE pseudo = CASE WHEN d.cat = 'Web' THEN 'admin' ELSE 'SeisSiete' END),
       d.diff, (ARRAY[50, 100, 150, 200, 300])[d.diff],
       CASE WHEN d.cat = 'Web' THEN 'dynamique' ELSE 'statique' END,
       CASE WHEN d.cat = 'Web' THEN NULL ELSE encode(sha256(convert_to(d.flag, 'UTF8')), 'hex') END,
       CASE WHEN d.cat IN ('Crypto', 'Forensic') THEN NULL ELSE d.image END,
       CASE WHEN d.cat = 'Web' THEN 'web' WHEN d.cat IN ('Crypto', 'Forensic') THEN 'fichier' ELSE 'vpn' END,
       CASE WHEN d.cat IN ('Crypto', 'Forensic') THEN '/fichiers/' || replace(split_part(d.image, '/', 2), ':1.0', '') || '.zip' END,
       d.port, d.duree, d.actif, now() - interval '100 days'
FROM t_defis d JOIN categorie c ON c.nom = d.cat;

-- -----------------------------------------------------------------------------
-- Indices (maquette "2 indices") et défi du jour (maquette "+40 pts")
-- -----------------------------------------------------------------------------
INSERT INTO indice (id_challenge, ordre, contenu, cout_points)
SELECT c.id_challenge, n,
       CASE n WHEN 1 THEN 'Indice 1 : commencez par identifier le point d''entrée.'
              ELSE 'Indice 2 : relisez attentivement la documentation de l''outil utilisé.' END,
       CASE n WHEN 1 THEN c.points / 10 ELSE c.points / 5 END
FROM challenge c CROSS JOIN generate_series(1, 2) n
WHERE c.difficulte >= 2;


-- -----------------------------------------------------------------------------
-- Badges (globaux + un par catégorie)
-- -----------------------------------------------------------------------------
INSERT INTO badge (nom_badge, description, icone, id_categorie, seuil_points) VALUES
    ('Premier pas',  'Valider son premier flag',          'star',   NULL,   1),
    ('Confirmé',     'Atteindre 500 points',              'medal',  NULL, 500),
    ('Expert',       'Atteindre 1000 points',             'trophy', NULL, 1000);
INSERT INTO badge (nom_badge, description, icone, id_categorie, seuil_points)
SELECT nom, 'Gagner 200 points en ' || nom, icone, id_categorie, 200 FROM categorie;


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

-- -----------------------------------------------------------------------------
-- Instances EN COURS (monitoring admin + maquette "Détail du défi")
-- -----------------------------------------------------------------------------
INSERT INTO instance (id_utilisateur, id_challenge, container_id, url_cible, port, statut, date_lancement, date_expiration)
SELECT u.id_utilisateur, c.id_challenge,
       encode(sha256(convert_to('live-' || u.pseudo, 'UTF8')), 'hex'),
       'https://chal-' || u.id_utilisateur || '.ctf.local', v.port, 'en_ligne',
       now() - v.depuis, now() - v.depuis + c.duree_instance_min * interval '1 minute'
FROM (VALUES ('darkhack3r', 'Command Injection — Convertisseur d''Images',     31001, interval '3 minutes'),
             ('darkhack3r', 'XSS Stockée — Bot Modérateur & Vol de Cookie',      31002, interval '12 minutes'),
             ('CyberNinja', 'Path Traversal / LFI — Inclusion de Fichiers',      31003, interval '20 minutes'),
             ('XOR_Queen',  'IDOR — API REST Étudiante Non Protégée',            31004, interval '35 minutes')   -- timeout (30 min) dépassé : à expirer
     ) AS v(pseudo, titre, port, depuis)
JOIN utilisateur u ON u.pseudo = v.pseudo
JOIN challenge c   ON c.titre  = v.titre;

-- Un défi en brouillon (non visible dans le catalogue) pour la démo du back-office
INSERT INTO challenge (titre, description, id_categorie, id_auteur, difficulte, points, type_flag, flag_hash, type_acces, fichier_url, est_actif)
SELECT 'Stéganographie PNG (brouillon)', 'Défi en cours de préparation.', id_categorie,
       (SELECT id_utilisateur FROM utilisateur WHERE pseudo = 'SeisSiete'),
       2, 100, 'statique', encode(sha256('CTF{h1dd3n_1n_p1x3ls}'::bytea), 'hex'), 'fichier', '/fichiers/for-stegano.zip', false
FROM categorie WHERE nom = 'Forensic';

-- Réseau et Système : nécessitent OpenVPN -> désactivés en V1 (leur historique reste dans les statistiques)
-- Crypto et Forensic : pas encore de fichier à télécharger, flags de test publics -> désactivés en V1 (V003)
UPDATE challenge SET est_actif = false WHERE type_acces IN ('vpn', 'fichier');

COMMIT;
