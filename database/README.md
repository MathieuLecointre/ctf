# Base de données — CTF UPJV (partie AGEA)

Responsable : **Abdellah HADJ ABDERRAHMANE**. Technologies : PostgreSQL 16 et Redis 7.

## Contenu
| Fichier | Rôle |
|---|---|
| `init/01_schema.sql` | MPD : 11 tables, clés, contraintes CHECK, index et index partiels |
| `init/02_fonctions_triggers.sql` | Règles métier dans la base : points et First Blood, badges automatiques, journal immuable, contrôle admin, expiration des instances |
| `init/03_vues.sql` | 16 vues : scoreboards, catalogue, profil, analytics admin, anti-triche |
| `init/04_roles.sh` | Rôles à moindre privilège : `ctf_app` (backend) et `ctf_readonly` (Grafana) |
| `init/05_seed.sql` | Données de test : **7 défis web conteneurisés** (images `ctf/web-*:1.0`, flag dynamique), 5 défis Crypto/Forensic à fichier (flag statique), 6 défis Réseau/Système désactivés (V2), ~30 joueurs, 30 jours d'historique, 3 scénarios de triche |
| `tests/test_regles_metier.sql` | 28 tests des règles métier (tous passent) |
| `ops/changer_mot_de_passe.sh` (+ `.sql`) | Exploitation : changer le mot de passe d'un compte (bcrypt), saisi sans être affiché |
| `migrations/V008__scores_multiples_de_5.sql` | Migration : bonus First Blood arrondi au multiple de 5, barèmes (points, coût des indices, bonus du jour) obligatoirement multiples de 5, recalcul des points déjà gagnés → un score est toujours un multiple de 5. Rejouable |
| `migrations/V006__totp_2fa.sql` | Migration (Ethan) : double authentification TOTP, colonnes `totp_secret_chiffre` (chiffré par l'API) et `totp_actif` |
| `migrations/V005__historique_demo_coherent.sql` | Migration : régénère l'historique des comptes de démo sur les 7 défis web uniquement (scores cohérents), défi du jour jusqu'à J+30, badge Expert à 1000 points. Ne touche pas aux vrais comptes |
| `migrations/V007__defis_crypto_forensic.sql` (+ `init/06_defis_crypto_forensic.sql`) | Migration : ajoute 2 défis jouables en conteneur, flag dynamique : 20 Crypto « Messagerie chiffrée de l'ENT » et 21 Forensic « Fuite de données sur l'ENT », avec 2 indices chacun. Identifiants fixes (= clés de `orchestrator/challenges.yml`), rejouable |
| `migrations/V004__classement_scores.sql` | Migration : plus de score négatif (indice compté seulement sur un défi résolu, score ≥ 0) et rang unique au classement |
| `migrations/V003__desactiver_defis_fichier.sql` | Migration : désactive les 5 défis Crypto/Forensic (pas de fichier, flags publics) |
| `migrations/V002__port_interne_8080.sql` | Migration : port interne 8080 pour les défis web (base déjà initialisée) |
| `docker-compose.database.yml` | Services `db` et `redis` à fusionner dans le compose principal |
| `.env.example` | Variables à copier dans `.env` (jamais commité) |

Les scripts de `init/` sont joués **automatiquement, dans l'ordre**, au premier démarrage du conteneur, **seulement si le volume `pgdata` est vide**.
Pour repartir de zéro en développement : `docker compose down -v && docker compose up -d`.
⚠ `-v` supprime toutes les données. Ne jamais le faire en production.

## Démarrage en local (depuis le dossier qui contient `database/`)
```bash
cp database/.env.example database/.env          # Windows PowerShell : Copy-Item database\.env.example database\.env
docker compose -f database/docker-compose.database.yml up -d
docker compose -f database/docker-compose.database.yml ps          # db et redis doivent être "healthy"
docker compose -f database/docker-compose.database.yml exec db psql -U postgres -d ctf
```
Tests : `docker compose -f database/docker-compose.database.yml exec -T db psql -U postgres -d ctf < database/tests/test_regles_metier.sql`
(PowerShell : `Get-Content database\tests\test_regles_metier.sql | docker compose -f database/docker-compose.database.yml exec -T db psql -U postgres -d ctf`).
Dans le compose principal à la racine du dépôt, le volume d'initialisation devient `./database/init`.

## Exploitation (VM1)
- **Changer un mot de passe** : `bash database/ops/changer_mot_de_passe.sh admin`. Le script demande le mot de passe deux fois, sans l'afficher (12 caractères minimum). ⚠ Ne jamais passer un mot de passe dans la ligne de commande (`-v mdp=...`) : avec `sudo`, il serait écrit en clair dans `/var/log/auth.log`, ainsi que dans l'historique du shell et la liste des processus.
- **Appliquer une migration** : `docker compose exec -T db psql -U postgres -d ctf < database/migrations/V00X__....sql` (dans l'ordre : V002, V003, V004, V005, V006, V007, V008…)

## Évolutions du schéma (migrations)
Les scripts `init/` ne sont plus rejoués une fois la base créée. Toute modification ultérieure passe par un fichier
`migrations/V00X__description.sql` (exemple : `V002__ajout_table_notification.sql`), appliqué à la main :
`docker compose exec -T db psql -U postgres -d ctf < database/migrations/V002__....sql`.
**Le backend ne crée jamais de tables** : pas de `Base.metadata.create_all()`. SQLAlchemy se mappe sur les tables existantes.

## Comptes de test (seed)
⚠ **Production (VM1)** : le dépôt est public, donc ce mot de passe est connu de tous. Changer au minimum les mots de passe des comptes admin (`admin`, `SeisSiete`) avec `ops/changer_mot_de_passe.sql` (voir plus bas).

Mot de passe commun : `Password123!` (hash bcrypt `$2a$`, compatible avec `bcrypt` et `passlib`).
- `admin` (admin), `SeisSiete` (admin, auteur des défis)
- `darkhack3r` : le joueur des maquettes. Il a une instance **en ligne** sur « Injection SQL basique ».
- `OxDEADBEEF`, `CyberNinja`, `Ghost_Protocol` : le haut du classement.
- Scénarios de démo anti-triche :
  - `h4x0r_bot` : brute-force de 45 flags en 90 s, **banni**.
  - `h4x0r_alt` : même adresse IP que le bot (multi-comptes).
  - `speedrunner` : défi de difficulté 4 validé en 25 s.

Flags : ceux des vrais défis (`challenges/*/Dockerfile`), stockés sous forme de hash. ⚠ Pour l'IDOR, c'est le flag renvoyé par l'application qui est retenu (`CTF{1d0r_br0k3n_0bj3ct_l3v3l_4uth_2026}`), car le README du défi en donne un autre.

## Place dans l'architecture (schéma de Hamza)
- PostgreSQL et Redis tournent en conteneurs sur **VM1** (10.1.136.58), dans le réseau interne `net_core` (172.20.0.0/24). Seule l'API y accède.
- **VM2** (10.1.136.73, « non fiable, jetable, sans secret ») **n'a aucun accès à la base**. L'orchestrateur de VM2 est sans état : c'est l'API de VM1 qui écrit tout en base.
- Les sauvegardes partent hors des VMs (gérées par Hamza).

## Types de défis (V1, validé le 30/11 avec Mathieu et Hamza)
| `type_acces` | Catégories | Conteneur | `type_flag` | Vérification du flag |
|---|---|---|---|---|
| `web` | Web (7 défis) | oui, sur VM2 via Traefik | `dynamique` | l'API recalcule `HMAC(FLAG_SECRET, id_utilisateur:id_challenge)` et compare avec `hmac.compare_digest`. Rien n'est stocké. |
| `fichier` | Crypto, Forensic | non (`fichier_url` à télécharger) | `statique` | `sha256(flag) == flag_hash`. **Désactivés en V1 (V003)** : fichiers pas encore créés, flags de test publics. À réactiver au S6 avec de nouveaux flags. |
| `vpn` | Réseau, Système | V2 (OpenVPN) | `statique` | désactivés en V1 (`est_actif = false`) |

Contraintes en base : statique ⇔ `flag_hash` renseigné ; dynamique ⇒ `web` ; `web`/`vpn` ⇒ `image_docker` ; `fichier` ⇒ `fichier_url`. Le trigger `instance_quota` refuse de lancer une instance pour un défi qui n'est pas `web` (hint `pas_de_conteneur`).
⚠ Pour le flag dynamique, chaque défi doit lire la variable d'environnement `FLAG` **au démarrage** du conteneur. Un `ARG FLAG` figé au build ne suffit pas.

## Contrat avec le backend (Ethan)
**Adresse IP du joueur (anti-triche)** : l'API se trouve derrière Traefik. Il faut donc lire l'IP dans `X-Forwarded-For`, en ne faisant confiance qu'à Traefik (uvicorn `--proxy-headers --forwarded-allow-ips=172.20.0.250`, IP fixe de Traefik sur `net_core`). Sinon, toutes les soumissions auront l'IP du conteneur Traefik.
À noter : les joueurs passent par le réseau de l'UPJV. `v_ip_partagees` donne donc un **indice**, pas une preuve.

**Vérifier un flag** : voir le tableau « Types de défis ». Statique : `sha256(flag_soumis)` comparé à `challenge.flag_hash`. Dynamique : HMAC recalculé. Le flag n'est jamais stocké en clair.
- **Flag dynamique** (`type_flag = 'dynamique'`) : `flag = "CTF{" + HMAC_SHA256(FLAG_SECRET, f"{id_utilisateur}:{id_challenge}")[:32] + "}"`.
  Il est calculé **sur VM1** (le secret ne quitte jamais VM1), transmis à l'orchestrateur, puis injecté dans le conteneur (variable `FLAG`). À la soumission, il est recalculé. Rien n'est stocké, et VM2 ne contient aucun secret.

**Enregistrer une soumission** : `INSERT INTO soumission (id_utilisateur, id_challenge, flag_soumis, est_valide, adresse_ip)`.
Le trigger calcule `points_attribues` (barème + bonus First Blood +15 / +10 / +5 % **arrondi au multiple de 5**, + bonus du défi du jour), efface le flag s'il est correct et attribue les badges.

| Erreur PostgreSQL | Cause | Réponse API conseillée |
|---|---|---|
| `23505` sur `uq_soumission_valide` | flag déjà validé | 200 avec « Flag déjà validé » (ou 409) |
| `23505` sur `uq_instance_active_par_defi` | une instance est déjà active ou en création pour ce défi | **409 Conflict** |
| `P0001`, hint `quota_instances` | déjà 2 instances actives pour ce joueur | **409 Conflict** |
| `P0001`, hint `pas_de_conteneur` | défi à fichier ou VPN : pas d'instance | 400 |
| `P0001`, hint `joueur_banni` | joueur banni | 403 |
| `P0001`, hint `defi_inactif` | défi masqué | 404 |
| `P0001`, hint `admin_requis` | ajustement par un non-admin | 403 |

**Instances**
- **Statuts (valeurs imposées par la base)** : `creation`, `en_ligne`, `arretee`, `expiree`, `erreur`.
- **Quota** : 2 instances actives maximum par joueur, et une seule par défi. Le trigger `instance_quota` refuse aussi le lancement pour un joueur banni ou un défi désactivé.
- Au lancement : `INSERT INTO instance (id_utilisateur, id_challenge, date_expiration)`, avec `date_expiration = now() + duree_instance_min`. Le statut vaut alors `'creation'`.
- **Prolongation +30 min** : `UPDATE instance SET date_expiration = date_expiration + interval '30 minutes'`. Ne jamais modifier `date_lancement`, qui sert au calcul des temps de résolution. Au-delà de 3 h, `ck_instance_duree_max` refuse : répondre **409**.
- L'API appelle ensuite l'orchestrateur de VM2 (mTLS, port 8443), qui renvoie le `container_id` et le port publié (31001, 31002...).
- Une fois le conteneur prêt : `UPDATE ... SET statut='en_ligne', container_id=..., url_cible=..., port=<port VM2>`. L'index `uq_instance_port_actif` interdit deux instances actives sur le même port.
- `challenge.type_acces` : `web` pour un défi en HTTPS via Traefik (seul cas en V1), `vpn` pour un défi qui passe par OpenVPN (évolution S6). En V1, l'API refuse de lancer les défis `vpn`.
- Arrêt ou flag validé : `statut='arretee', date_fin=now()`. Échec de création : `statut='erreur', date_fin=now()`.
- Réinitialiser : passer l'ancienne instance en `'arretee'` et en créer une nouvelle, dans la même transaction.
- Timeout : appeler `SELECT * FROM fn_expirer_instances();` toutes les 30 à 60 s. La fonction renvoie `id_instance` et `container_id` des instances expirées. L'API appelle alors `DELETE /instances/{id}` sur l'orchestrateur, qui supprime le conteneur et la route Traefik.
- Au lancement, l'API envoie `ttl_minutes = challenge.duree_instance_min` à l'orchestrateur (refusé au-delà de 180, comme le CHECK de la base).

**Score** : jamais stocké, jamais négatif. Il se lit dans `v_score_joueur` / `v_scoreboard`, ou avec `fn_score_joueur(id)`. Le coût d'un indice n'est retiré que si le défi est résolu. **Rang** : unique (`ROW_NUMBER`) ; à score égal, passe devant celui qui a atteint ce score en premier, puis le compte le plus ancien.

## Vues disponibles
| Usage | Vues |
|---|---|
| Classements | `v_scoreboard`, `v_scoreboard_semaine`, `v_activite_recente` |
| Catalogue et profil | `v_catalogue`, `v_stats_challenge`, `v_competences_joueur`, `v_activite_journaliere`, `v_historique_joueur`, `v_score_joueur` |
| Admin | `v_kpi_plateforme`, `v_instances_actives`, `v_temps_resolution`, `v_temps_moyen_resolution` |
| Anti-triche | `v_detection_bruteforce`, `v_resolutions_suspectes`, `v_ip_partagees` |

## Redis (aucune donnée de référence, pas de sauvegarde)
| Clé / canal | Usage | TTL |
|---|---|---|
| `ratelimit:instance:{id_utilisateur}` | nombre de lancements par minute (CDC §4) | 60 s |
| `ratelimit:flag:{id_utilisateur}` | nombre de soumissions par minute (anti brute-force) | 60 s |
| `lock:instance:{id_utilisateur}` | verrou anti double-clic pendant la création (`SET NX`) | 30 s |
| canal pub/sub `scoreboard` | diffusion WebSocket à chaque flag validé | — |
| `cache:scoreboard` | cache du classement | 5 s |

## Historique des versions
- **v1.9 (10/12)** : migration `V008` : scores toujours « ronds ». Le bonus First Blood donnait des demi-points (150 × 1,15 = 172,5 → 173, d'où des scores comme 1093) ; il est désormais arrondi au multiple de 5 le plus proche (150 pts → +25 / +15 / +10). Contraintes `ck_challenge_points_multiple_5`, `ck_indice_cout_multiple_5`, `ck_defi_bonus_multiple_5`. Les points déjà gagnés sont recalculés (journal immuable déverrouillé le temps du seul UPDATE, dans la transaction), badges complétés. Intègre aussi V006 (2FA TOTP, Ethan) et V007 (défis Crypto/Forensic, Hamza) : 9 défis actifs. 28 tests.
- **v1.8 (8/12)** : migration `V005` : l'historique des comptes de démo (`@ctf-upjv.test`) est régénéré **uniquement sur les 7 défis web actifs**, sans indice ni ajustement. Score = somme des points gagnés sur les défis (barème, First Blood, défi du jour), nombre de défis résolus ≤ 7. Défi du jour de J-7 à J+30. Badge Expert à 1000 points. Les vrais comptes ne sont pas touchés. Bloc d'historique identique dans le seed et dans V005. 25 tests.
- **v1.7 (7/12)** : migration `V004` : plus aucun score négatif (indice compté seulement sur un défi résolu, score ≥ 0) et rang unique au classement (`ROW_NUMBER` au lieu de `RANK`). Bugs signalés par Hamza et Mathieu. 24 tests.
- **v1.6 (7/12)** : migration `V003` (les 5 défis à fichier sont désactivés, seuls les 7 défis web restent actifs en V1), seed aligné ; script `ops/changer_mot_de_passe.sh` (saisie masquée, plus rien dans les logs `sudo`, à la demande de Hamza) ; 22 tests.
- **v1.5 (2/12)** : script `ops/changer_mot_de_passe.sql` ; IP de Traefik 172.20.0.250 ; les 7 défis web écoutent en non-root sur le **port 8080** (PR #7) → `port_interne` = 8080 dans le seed, valeur par défaut 8080. Migration `migrations/V002__port_interne_8080.sql` pour une base déjà initialisée.
- **v1.4 (30/11)** : types de défis `web` / `fichier` / `vpn` (`fichier_url`, `image_docker` facultatif pour les fichiers), 7 défis web actifs en flag dynamique, Crypto/Forensic à fichier, Réseau/Système désactivés, cohérence des flags par CHECK, aucune instance pour un défi non web, `ctf_readonly` limité aux vues, 21 tests.
- **v1.3 (30/11)** : 2 instances actives par joueur (une seule par défi), trigger `instance_quota`, plafond de 3 h (`ck_instance_duree_max`), durée d'instance limitée à 180 min, seed basé sur les vrais défis du dépôt, 18 tests.
- **v1.2 (30/11)** : chemin `./init` dans le compose, `.gitattributes` (LF), section « Démarrage en local ».
- **v1.1 (29/11)** : adaptation à l'architecture 2 VMs (`type_acces`, port VM2 unique, `X-Forwarded-For`).
- **v1 (29/11)** : première version (11 tables, 16 vues, triggers, rôles, seed).
