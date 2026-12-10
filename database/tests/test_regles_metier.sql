-- =============================================================================
--  CTF UPJV — Tests des règles métier (v1.9)
--  Chaque test essaie volontairement de tricher : les lignes ERROR sont ATTENDUES.
--  Lancer sur une base fraîchement initialisée (après le seed).
-- =============================================================================
\set ON_ERROR_STOP 0
\set VERBOSITY terse
SET ROLE ctf_app;

\echo '--- T1 double flag valide (attendu : erreur uq_soumission_valide)'
INSERT INTO soumission(id_utilisateur,id_challenge,est_valide) SELECT s.id_utilisateur,s.id_challenge,true FROM soumission s WHERE est_valide LIMIT 1;

\echo '--- T2 deuxieme instance active sur le MEME defi (CyberNinja en a 1) (attendu : erreur uq_instance_active_par_defi => 409)'
INSERT INTO instance(id_utilisateur,id_challenge,date_expiration)
SELECT u.id_utilisateur, c.id_challenge, now()+interval '1 hour' FROM utilisateur u, challenge c
WHERE u.pseudo='CyberNinja' AND c.titre LIKE 'Path Traversal%';

\echo '--- T3 troisieme instance active (darkhack3r en a deja 2) (attendu : erreur Quota atteint => 409)'
INSERT INTO instance(id_utilisateur,id_challenge,date_expiration)
SELECT u.id_utilisateur, c.id_challenge, now()+interval '1 hour' FROM utilisateur u, challenge c
WHERE u.pseudo='darkhack3r' AND c.titre LIKE 'IDOR%';

\echo '--- T4 lancement d instance par un joueur banni (attendu : erreur banni : lancement refuse)'
INSERT INTO instance(id_utilisateur,id_challenge,date_expiration)
SELECT u.id_utilisateur, c.id_challenge, now()+interval '1 hour' FROM utilisateur u, challenge c
WHERE u.pseudo='h4x0r_bot' AND c.titre LIKE 'IDOR%';

\echo '--- T5 instance prolongee au-dela de 3 h (attendu : erreur ck_instance_duree_max)'
UPDATE instance SET date_expiration = date_lancement + interval '4 hours'
WHERE id_utilisateur=(SELECT id_utilisateur FROM utilisateur WHERE pseudo='CyberNinja') AND statut='en_ligne';

\echo '--- T6 soumission d un joueur banni (attendu : erreur banni : soumission refusee)'
INSERT INTO soumission(id_utilisateur,id_challenge,flag_soumis,est_valide)
SELECT id_utilisateur,(SELECT min(id_challenge) FROM challenge WHERE est_actif),'CTF{x}',false FROM utilisateur WHERE pseudo='h4x0r_bot';

\echo '--- T7 soumission sur defi desactive (attendu : erreur defi desactive)'
INSERT INTO soumission(id_utilisateur,id_challenge,flag_soumis,est_valide)
SELECT (SELECT id_utilisateur FROM utilisateur WHERE pseudo='newbie_ctf'), id_challenge,'CTF{x}',false FROM challenge WHERE NOT est_actif LIMIT 1;

\echo '--- T8 flag valide envoye en clair (attendu : OK, flag efface, 50 points, badge Premier pas)'
INSERT INTO soumission(id_utilisateur,id_challenge,flag_soumis,est_valide)
SELECT id_utilisateur,(SELECT id_challenge FROM challenge WHERE titre LIKE 'IDOR%'),'CTF{flag_dynamique_du_joueur}',true
FROM utilisateur WHERE pseudo='newbie_ctf' RETURNING flag_soumis, points_attribues;
SELECT b.nom_badge FROM obtention_badge o JOIN badge b USING(id_badge) JOIN utilisateur u USING(id_utilisateur) WHERE u.pseudo='newbie_ctf';

\echo '--- T9 modification d une soumission (attendu : erreur journal immuable)'
UPDATE soumission SET est_valide=true WHERE id_soumission=1;

\echo '--- T10 suppression d une soumission par l appli (attendu : permission denied)'
DELETE FROM soumission WHERE id_soumission=1;

\echo '--- T11 ajustement de score par un non-admin (attendu : erreur n est pas administrateur)'
INSERT INTO ajustement_score(id_utilisateur,id_admin,delta_points,motif)
SELECT u.id_utilisateur,u.id_utilisateur,1000,'auto-triche' FROM utilisateur u WHERE pseudo='newbie_ctf';

\echo '--- T12 defi statique sans hash de flag (attendu : erreur ck_challenge_flag_coherent)'
INSERT INTO challenge(titre,description,id_categorie,difficulte,points,image_docker) VALUES ('X','x',1,1,10,'x');

\echo '--- T13 email deja pris avec une casse differente (attendu : erreur uq_utilisateur_email)'
INSERT INTO utilisateur(pseudo,email,mot_de_passe_hash) VALUES ('nouveau','DARKHACK3R@ctf-upjv.test','x');

\echo '--- T14 deux instances actives sur le meme port de VM2 (attendu : erreur uq_instance_port_actif)'
INSERT INTO instance(id_utilisateur,id_challenge,port,date_expiration)
SELECT u.id_utilisateur, c.id_challenge, 31001, now()+interval '1 hour' FROM utilisateur u, challenge c
WHERE u.pseudo='newbie_ctf' AND c.titre LIKE 'IDOR%';

\echo '--- T15 expiration des instances (attendu : 1 ligne, l instance de XOR_Queen)'
SELECT * FROM fn_expirer_instances();

\echo '--- T16 Grafana lit une vue (OK : 26) puis la table utilisateur (attendu : permission denied)'
RESET ROLE; SET ROLE ctf_readonly;
SELECT count(*) AS nb_lignes_scoreboard FROM v_scoreboard;
SELECT mot_de_passe_hash FROM utilisateur LIMIT 1;
RESET ROLE;

\echo '--- T17 hash bcrypt compatible avec le backend (attendu : t)'
SELECT mot_de_passe_hash = crypt('Password123!', mot_de_passe_hash) AS mdp_ok, left(mot_de_passe_hash,7) AS prefixe
FROM utilisateur WHERE pseudo='darkhack3r';

\echo '--- T18 verification d un flag statique par hash, comme le fera le backend (attendu : t)'
SELECT flag_hash = encode(sha256(convert_to('CTF{m3t4d4t4_t3lls_4ll}','UTF8')),'hex') AS flag_ok
FROM challenge WHERE titre = 'Forensic Basics';

\echo '--- T19 lancement d une instance pour un defi a fichier, meme actif (attendu : erreur ne se joue pas dans un conteneur)'
UPDATE challenge SET est_actif = true WHERE titre = 'Forensic Basics';
INSERT INTO instance(id_utilisateur,id_challenge,date_expiration)
SELECT u.id_utilisateur, c.id_challenge, now()+interval '1 hour' FROM utilisateur u, challenge c
WHERE u.pseudo='newbie_ctf' AND c.titre='Forensic Basics';
UPDATE challenge SET est_actif = false WHERE titre = 'Forensic Basics';

\echo '--- T20 flag dynamique sur un defi sans conteneur (attendu : erreur ck_challenge_flag_dynamique)'
UPDATE challenge SET type_flag='dynamique', flag_hash=NULL WHERE titre='Forensic Basics';

\echo '--- T21 Grafana ne lit plus aucune table, meme categorie (attendu : permission denied)'
SET ROLE ctf_readonly; SELECT count(*) FROM categorie; RESET ROLE;

\echo '--- T22 seuls les defis en conteneur sont actifs : 7 web + Crypto + Forensic (attendu : 9 | 9)'
SELECT count(*) FILTER (WHERE est_actif) AS actifs, count(*) FILTER (WHERE est_actif AND type_acces='web') AS web FROM challenge;

\echo '--- T23 aucun score negatif, meme avec un indice debloque sur un defi non resolu (attendu : 0)'
SELECT count(*) AS scores_negatifs FROM v_score_joueur WHERE score < 0;

\echo '--- T24 rangs uniques au classement, meme a score egal (attendu : 0)'
SELECT count(*) - count(DISTINCT rang) AS rangs_en_double FROM v_scoreboard;

\echo '--- T25 donnees de demo coherentes : aucun point gagne sur un defi inactif ou non web (attendu : 0)'
SELECT count(*) AS points_hors_defis_jouables FROM soumission s JOIN challenge c USING (id_challenge)
WHERE s.est_valide AND (c.type_acces <> 'web' OR NOT c.est_actif)
  AND s.id_utilisateur IN (SELECT id_utilisateur FROM utilisateur WHERE email LIKE '%@ctf-upjv.test');

\echo '--- T26 First Blood arrondi a 5 sur un defi de 150 pts : 1er, 2e, 3e (attendu : 175 | 165 | 160)'
INSERT INTO soumission(id_utilisateur,id_challenge,est_valide)
SELECT id_utilisateur, 21, true FROM utilisateur WHERE pseudo='newbie_ctf' RETURNING points_attribues;
INSERT INTO soumission(id_utilisateur,id_challenge,est_valide)
SELECT id_utilisateur, 21, true FROM utilisateur WHERE pseudo='Script_Kiddie' RETURNING points_attribues;
INSERT INTO soumission(id_utilisateur,id_challenge,est_valide)
SELECT id_utilisateur, 21, true FROM utilisateur WHERE pseudo='CipherPunk' RETURNING points_attribues;

\echo '--- T27 defi avec un bareme non multiple de 5 (attendu : erreur ck_challenge_points_multiple_5)'
UPDATE challenge SET points = 123 WHERE id_challenge = 21;

\echo '--- T28 tous les scores du classement sont des multiples de 5 (attendu : 0)'
SELECT count(*) AS scores_non_ronds FROM v_scoreboard WHERE score % 5 <> 0;
