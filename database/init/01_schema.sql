-- =============================================================================
--  CTF UPJV — SAE S5 BUT Informatique
--  01_schema.sql : Modèle Physique de Données (MPD) — PostgreSQL 16
--  Auteur : Abdellah HADJ ABDERRAHMANE (AGEA)
--  Exécuté automatiquement au PREMIER démarrage du conteneur (volume pgdata vide)
--  via /docker-entrypoint-initdb.d. Base : ctf
-- =============================================================================

BEGIN;

-- pgcrypto : hachage bcrypt des comptes de test (crypt/gen_salt)
CREATE EXTENSION IF NOT EXISTS pgcrypto;

-- -----------------------------------------------------------------------------
-- CATEGORIE : référentiel des catégories de défis (évite le texte libre)
-- -----------------------------------------------------------------------------
CREATE TABLE categorie (
    id_categorie   INT GENERATED ALWAYS AS IDENTITY,
    nom            VARCHAR(50)  NOT NULL,
    couleur        CHAR(7)      NOT NULL DEFAULT '#7ec8ff',
    icone          VARCHAR(50),
    CONSTRAINT pk_categorie        PRIMARY KEY (id_categorie),
    CONSTRAINT uq_categorie_nom    UNIQUE (nom),
    CONSTRAINT ck_categorie_couleur CHECK (couleur ~ '^#[0-9a-fA-F]{6}$')
);

-- -----------------------------------------------------------------------------
-- UTILISATEUR : joueurs et administrateurs
-- -----------------------------------------------------------------------------
CREATE TABLE utilisateur (
    id_utilisateur          INT GENERATED ALWAYS AS IDENTITY,
    pseudo                  VARCHAR(50)  NOT NULL,
    email                   VARCHAR(255) NOT NULL,
    mot_de_passe_hash       VARCHAR(255) NOT NULL,          -- bcrypt ou argon2id, JAMAIS en clair
    role                    VARCHAR(20)  NOT NULL DEFAULT 'joueur',
    date_inscription        TIMESTAMPTZ  NOT NULL DEFAULT now(),
    date_derniere_connexion TIMESTAMPTZ,
    est_banni               BOOLEAN      NOT NULL DEFAULT false,
    date_bannissement       TIMESTAMPTZ,
    motif_bannissement      VARCHAR(255),
    bio                     VARCHAR(500),
    avatar_url              VARCHAR(255),
    github_url              VARCHAR(255),
    discord_pseudo          VARCHAR(50),
    x_url                   VARCHAR(255),
    totp_secret_chiffre     VARCHAR(255),                   -- secret TOTP Base32 chiffré (Fernet), JAMAIS en clair
    totp_actif              BOOLEAN      NOT NULL DEFAULT false,
    CONSTRAINT pk_utilisateur        PRIMARY KEY (id_utilisateur),
    CONSTRAINT ck_utilisateur_role   CHECK (role IN ('joueur', 'admin')),
    CONSTRAINT ck_utilisateur_pseudo CHECK (pseudo ~ '^[A-Za-z0-9_.-]{3,50}$'),
    CONSTRAINT ck_utilisateur_email  CHECK (email ~ '^[^@[:space:]]+@[^@[:space:]]+\.[^@[:space:]]+$'),
    CONSTRAINT ck_utilisateur_ban    CHECK (est_banni = (date_bannissement IS NOT NULL)),
    CONSTRAINT ck_utilisateur_totp   CHECK (NOT totp_actif OR totp_secret_chiffre IS NOT NULL)
);
-- Unicité insensible à la casse ("DarkHack3r" = "darkhack3r")
CREATE UNIQUE INDEX uq_utilisateur_pseudo ON utilisateur (lower(pseudo));
CREATE UNIQUE INDEX uq_utilisateur_email  ON utilisateur (lower(email));

-- -----------------------------------------------------------------------------
-- CHALLENGE : défis (un défi = une image Docker)
-- -----------------------------------------------------------------------------
CREATE TABLE challenge (
    id_challenge        INT GENERATED ALWAYS AS IDENTITY,
    titre               VARCHAR(100)  NOT NULL,
    description         TEXT          NOT NULL,
    id_categorie        INT           NOT NULL,
    id_auteur           INT,                                  -- "Par : SeisSiete"
    difficulte          SMALLINT      NOT NULL,
    points              INT           NOT NULL,
    type_flag           VARCHAR(10)   NOT NULL DEFAULT 'statique',
    flag_hash           CHAR(64),                             -- SHA-256 hex du flag statique
    image_docker        VARCHAR(150),                         -- obligatoire si le défi lance un conteneur
    type_acces          VARCHAR(10)   NOT NULL DEFAULT 'web', -- web : conteneur HTTPS via Traefik ; fichier : à télécharger ; vpn : V2
    fichier_url         VARCHAR(255),                         -- lien du fichier à télécharger (défis 'fichier')
    port_interne        INT           NOT NULL DEFAULT 8080,  -- port exposé DANS le conteneur (défis non-root : 8080)
    duree_instance_min  SMALLINT      NOT NULL DEFAULT 60,    -- timeout de l'instance
    ram_max_mo          INT           NOT NULL DEFAULT 256,   -- limite mémoire du conteneur
    cpu_max             NUMERIC(3,2)  NOT NULL DEFAULT 0.50,  -- limite CPU (nb de cœurs)
    est_actif           BOOLEAN       NOT NULL DEFAULT false, -- masqué tant que non activé
    date_creation       TIMESTAMPTZ   NOT NULL DEFAULT now(),
    date_modification   TIMESTAMPTZ,
    CONSTRAINT pk_challenge             PRIMARY KEY (id_challenge),
    CONSTRAINT uq_challenge_titre       UNIQUE (titre),
    CONSTRAINT fk_challenge_categorie   FOREIGN KEY (id_categorie) REFERENCES categorie (id_categorie) ON DELETE RESTRICT,
    CONSTRAINT fk_challenge_auteur      FOREIGN KEY (id_auteur)    REFERENCES utilisateur (id_utilisateur) ON DELETE SET NULL,
    CONSTRAINT ck_challenge_difficulte  CHECK (difficulte BETWEEN 1 AND 5),
    CONSTRAINT ck_challenge_points      CHECK (points > 0),
    CONSTRAINT ck_challenge_points_multiple_5 CHECK (points % 5 = 0),   -- scores toujours ronds (V008)
    CONSTRAINT ck_challenge_type_flag   CHECK (type_flag IN ('statique', 'dynamique')),
    CONSTRAINT ck_challenge_flag_hash   CHECK (flag_hash IS NULL OR flag_hash ~ '^[0-9a-f]{64}$'),
    CONSTRAINT ck_challenge_flag_coherent CHECK ((type_flag = 'statique') = (flag_hash IS NOT NULL)),  -- statique <=> hash stocké
    CONSTRAINT ck_challenge_flag_dynamique CHECK (type_flag = 'statique' OR type_acces = 'web'),         -- HMAC injecté dans un conteneur
    CONSTRAINT ck_challenge_image       CHECK (type_acces = 'fichier' OR image_docker IS NOT NULL),
    CONSTRAINT ck_challenge_fichier     CHECK (type_acces <> 'fichier' OR fichier_url IS NOT NULL),
    CONSTRAINT ck_challenge_type_acces  CHECK (type_acces IN ('web', 'fichier', 'vpn')),
    CONSTRAINT ck_challenge_port        CHECK (port_interne BETWEEN 1 AND 65535),
    CONSTRAINT ck_challenge_duree       CHECK (duree_instance_min BETWEEN 5 AND 180),
    CONSTRAINT ck_challenge_ram         CHECK (ram_max_mo BETWEEN 32 AND 4096),
    CONSTRAINT ck_challenge_cpu         CHECK (cpu_max > 0 AND cpu_max <= 4)
);
CREATE INDEX ix_challenge_categorie ON challenge (id_categorie);
CREATE INDEX ix_challenge_actif     ON challenge (id_categorie, difficulte) WHERE est_actif;

-- -----------------------------------------------------------------------------
-- INSTANCE : conteneur Docker lancé par un joueur pour un défi
-- -----------------------------------------------------------------------------
CREATE TABLE instance (
    id_instance      BIGINT GENERATED ALWAYS AS IDENTITY,
    id_utilisateur   INT          NOT NULL,
    id_challenge     INT          NOT NULL,
    container_id     VARCHAR(64),                 -- ID Docker (NULL pendant la création)
    url_cible        VARCHAR(255),                -- URL donnée au joueur (HTTPS via Traefik VM1)
    port             INT,                         -- port publié sur VM2 (10.10.10.2:31001), cible de Traefik
    statut           VARCHAR(20)  NOT NULL DEFAULT 'creation',
    date_lancement   TIMESTAMPTZ  NOT NULL DEFAULT now(),
    date_expiration  TIMESTAMPTZ  NOT NULL,       -- date_lancement + duree_instance_min
    date_fin         TIMESTAMPTZ,                 -- arrêt réel (flag, bouton, timeout, erreur)
    CONSTRAINT pk_instance              PRIMARY KEY (id_instance),
    CONSTRAINT fk_instance_utilisateur  FOREIGN KEY (id_utilisateur) REFERENCES utilisateur (id_utilisateur) ON DELETE RESTRICT,
    CONSTRAINT fk_instance_challenge    FOREIGN KEY (id_challenge)   REFERENCES challenge (id_challenge)     ON DELETE RESTRICT,
    CONSTRAINT ck_instance_statut       CHECK (statut IN ('creation', 'en_ligne', 'arretee', 'expiree', 'erreur')),
    CONSTRAINT ck_instance_port         CHECK (port IS NULL OR port BETWEEN 1 AND 65535),
    CONSTRAINT ck_instance_expiration   CHECK (date_expiration > date_lancement),
    CONSTRAINT ck_instance_duree_max    CHECK (date_expiration <= date_lancement + interval '3 hours'),  -- plafond des prolongations
    CONSTRAINT ck_instance_fin          CHECK (date_fin IS NULL OR date_fin >= date_lancement),
    CONSTRAINT ck_instance_fin_statut   CHECK ((statut IN ('arretee', 'expiree', 'erreur')) = (date_fin IS NOT NULL)),
    CONSTRAINT ck_instance_en_ligne     CHECK (statut <> 'en_ligne' OR (container_id IS NOT NULL AND url_cible IS NOT NULL))
);
-- RÈGLE MÉTIER (CDC §3.4 double-clic -> 409) : une seule instance active par joueur ET par défi.
-- Le plafond de 2 instances actives par joueur est garanti par le trigger instance_quota (02).
CREATE UNIQUE INDEX uq_instance_active_par_defi
    ON instance (id_utilisateur, id_challenge) WHERE statut IN ('creation', 'en_ligne');
-- Job de nettoyage du backend : instances actives dont le timeout est dépassé
-- Deux instances actives ne peuvent pas utiliser le même port sur VM2
CREATE UNIQUE INDEX uq_instance_port_actif
    ON instance (port) WHERE statut IN ('creation', 'en_ligne') AND port IS NOT NULL;
CREATE INDEX ix_instance_expiration ON instance (date_expiration) WHERE statut IN ('creation', 'en_ligne');
CREATE INDEX ix_instance_joueur_defi ON instance (id_utilisateur, id_challenge, date_lancement);

-- -----------------------------------------------------------------------------
-- SOUMISSION : chaque tentative de flag (journal anti-triche)
-- -----------------------------------------------------------------------------
CREATE TABLE soumission (
    id_soumission    BIGINT GENERATED ALWAYS AS IDENTITY,
    id_utilisateur   INT          NOT NULL,
    id_challenge     INT          NOT NULL,
    flag_soumis      VARCHAR(255),                -- conservé UNIQUEMENT si faux
    est_valide       BOOLEAN      NOT NULL,
    points_attribues INT          NOT NULL DEFAULT 0,  -- calculé par trigger (first blood, défi du jour)
    date_soumission  TIMESTAMPTZ  NOT NULL DEFAULT now(),
    adresse_ip       INET,
    CONSTRAINT pk_soumission             PRIMARY KEY (id_soumission),
    CONSTRAINT fk_soumission_utilisateur FOREIGN KEY (id_utilisateur) REFERENCES utilisateur (id_utilisateur) ON DELETE RESTRICT,
    CONSTRAINT fk_soumission_challenge   FOREIGN KEY (id_challenge)   REFERENCES challenge (id_challenge)     ON DELETE RESTRICT,
    CONSTRAINT ck_soumission_flag_clair  CHECK (NOT est_valide OR flag_soumis IS NULL),
    CONSTRAINT ck_soumission_points      CHECK (points_attribues >= 0 AND (est_valide OR points_attribues = 0))
);
-- RÈGLE MÉTIER (CDC §3.4 "Flag déjà validé") : un seul flag valide par joueur et par défi.
CREATE UNIQUE INDEX uq_soumission_valide
    ON soumission (id_utilisateur, id_challenge) WHERE est_valide;
CREATE INDEX ix_soumission_joueur_date ON soumission (id_utilisateur, date_soumission);
CREATE INDEX ix_soumission_defi_date   ON soumission (id_challenge, date_soumission);
CREATE INDEX ix_soumission_valides     ON soumission (date_soumission DESC) WHERE est_valide;

-- -----------------------------------------------------------------------------
-- BADGE / OBTENTION_BADGE
-- -----------------------------------------------------------------------------
CREATE TABLE badge (
    id_badge      INT GENERATED ALWAYS AS IDENTITY,
    nom_badge     VARCHAR(100) NOT NULL,
    description   VARCHAR(255),
    icone         VARCHAR(50),
    id_categorie  INT,                 -- NULL = badge global (score total) ; sinon points dans la catégorie
    seuil_points  INT          NOT NULL,
    CONSTRAINT pk_badge           PRIMARY KEY (id_badge),
    CONSTRAINT uq_badge_nom       UNIQUE (nom_badge),
    CONSTRAINT fk_badge_categorie FOREIGN KEY (id_categorie) REFERENCES categorie (id_categorie) ON DELETE CASCADE,
    CONSTRAINT ck_badge_seuil     CHECK (seuil_points >= 0)
);

CREATE TABLE obtention_badge (
    id_utilisateur  INT          NOT NULL,
    id_badge        INT          NOT NULL,
    date_obtention  TIMESTAMPTZ  NOT NULL DEFAULT now(),
    CONSTRAINT pk_obtention_badge PRIMARY KEY (id_utilisateur, id_badge),
    CONSTRAINT fk_obtention_utilisateur FOREIGN KEY (id_utilisateur) REFERENCES utilisateur (id_utilisateur) ON DELETE CASCADE,
    CONSTRAINT fk_obtention_badge       FOREIGN KEY (id_badge)       REFERENCES badge (id_badge)             ON DELETE CASCADE
);
CREATE INDEX ix_obtention_badge_badge ON obtention_badge (id_badge);

-- -----------------------------------------------------------------------------
-- AJUSTEMENT_SCORE : correction manuelle du score par un admin (trace d'audit)
-- -----------------------------------------------------------------------------
CREATE TABLE ajustement_score (
    id_ajustement    INT GENERATED ALWAYS AS IDENTITY,
    id_utilisateur   INT          NOT NULL,
    id_admin         INT          NOT NULL,
    delta_points     INT          NOT NULL,
    motif            VARCHAR(255) NOT NULL,
    date_ajustement  TIMESTAMPTZ  NOT NULL DEFAULT now(),
    CONSTRAINT pk_ajustement_score PRIMARY KEY (id_ajustement),
    CONSTRAINT fk_ajustement_joueur FOREIGN KEY (id_utilisateur) REFERENCES utilisateur (id_utilisateur) ON DELETE RESTRICT,
    CONSTRAINT fk_ajustement_admin  FOREIGN KEY (id_admin)       REFERENCES utilisateur (id_utilisateur) ON DELETE RESTRICT,
    CONSTRAINT ck_ajustement_delta  CHECK (delta_points <> 0)
);
CREATE INDEX ix_ajustement_joueur ON ajustement_score (id_utilisateur);

-- -----------------------------------------------------------------------------
-- INDICE / INDICE_DEBLOQUE : indices progressifs (maquette "2 indices")
-- -----------------------------------------------------------------------------
CREATE TABLE indice (
    id_indice     INT GENERATED ALWAYS AS IDENTITY,
    id_challenge  INT       NOT NULL,
    ordre         SMALLINT  NOT NULL,
    contenu       TEXT      NOT NULL,
    cout_points   INT       NOT NULL DEFAULT 0,
    CONSTRAINT pk_indice            PRIMARY KEY (id_indice),
    CONSTRAINT fk_indice_challenge  FOREIGN KEY (id_challenge) REFERENCES challenge (id_challenge) ON DELETE CASCADE,
    CONSTRAINT uq_indice_ordre      UNIQUE (id_challenge, ordre),
    CONSTRAINT ck_indice_ordre      CHECK (ordre >= 1),
    CONSTRAINT ck_indice_cout       CHECK (cout_points >= 0),
    CONSTRAINT ck_indice_cout_multiple_5 CHECK (cout_points % 5 = 0)
);

CREATE TABLE indice_debloque (
    id_utilisateur  INT          NOT NULL,
    id_indice       INT          NOT NULL,
    date_deblocage  TIMESTAMPTZ  NOT NULL DEFAULT now(),
    CONSTRAINT pk_indice_debloque PRIMARY KEY (id_utilisateur, id_indice),
    CONSTRAINT fk_indice_debloque_utilisateur FOREIGN KEY (id_utilisateur) REFERENCES utilisateur (id_utilisateur) ON DELETE CASCADE,
    CONSTRAINT fk_indice_debloque_indice      FOREIGN KEY (id_indice)      REFERENCES indice (id_indice)           ON DELETE CASCADE
);

-- -----------------------------------------------------------------------------
-- DEFI_DU_JOUR : "Objectif du jour" de la page d'accueil
-- -----------------------------------------------------------------------------
CREATE TABLE defi_du_jour (
    date_jour     DATE  NOT NULL,
    id_challenge  INT   NOT NULL,
    bonus_points  INT   NOT NULL DEFAULT 0,
    CONSTRAINT pk_defi_du_jour   PRIMARY KEY (date_jour),
    CONSTRAINT fk_defi_challenge FOREIGN KEY (id_challenge) REFERENCES challenge (id_challenge) ON DELETE CASCADE,
    CONSTRAINT ck_defi_bonus     CHECK (bonus_points >= 0),
    CONSTRAINT ck_defi_bonus_multiple_5 CHECK (bonus_points % 5 = 0)
);

-- -----------------------------------------------------------------------------
-- Documentation embarquée (visible avec \d+ dans psql, et dans DBeaver/pgAdmin)
-- -----------------------------------------------------------------------------
COMMENT ON TABLE utilisateur      IS 'Joueurs et administrateurs de la plateforme';
COMMENT ON TABLE categorie        IS 'Référentiel des catégories de défis (Web, Réseau, Crypto, Système, Forensic...)';
COMMENT ON TABLE challenge        IS 'Défis CTF ; chaque défi correspond à une image Docker';
COMMENT ON TABLE instance         IS 'Conteneurs Docker lancés par les joueurs (cycle de vie complet)';
COMMENT ON TABLE soumission       IS 'Journal de toutes les tentatives de flag (base de l''analyse anti-triche)';
COMMENT ON TABLE badge            IS 'Badges débloquables (globaux ou par catégorie)';
COMMENT ON TABLE obtention_badge  IS 'Badges obtenus par chaque joueur';
COMMENT ON TABLE ajustement_score IS 'Corrections manuelles de score par un administrateur (audit)';
COMMENT ON TABLE indice           IS 'Indices progressifs d''un défi';
COMMENT ON TABLE indice_debloque  IS 'Indices débloqués par chaque joueur';
COMMENT ON TABLE defi_du_jour     IS 'Défi mis en avant chaque jour sur la page d''accueil';
COMMENT ON COLUMN challenge.flag_hash      IS 'SHA-256 (hex) du flag statique ; le flag n''est jamais stocké en clair';
COMMENT ON COLUMN challenge.type_flag      IS 'statique : flag fixe haché (défis à fichier) ; dynamique : flag HMAC propre à chaque joueur, calculé par l''API sur VM1 et injecté dans le conteneur (défis web), rien en base';
COMMENT ON COLUMN soumission.flag_soumis   IS 'Flag saisi, conservé seulement pour les tentatives fausses';
COMMENT ON COLUMN soumission.points_attribues IS 'Points réellement gagnés (bonus first blood et défi du jour inclus), calculés par trigger';
COMMENT ON COLUMN challenge.type_acces      IS 'web : conteneur HTTPS via Traefik ; fichier : pas de conteneur, fichier à télécharger ; vpn : nécessite OpenVPN (V2)';
COMMENT ON COLUMN challenge.fichier_url     IS 'Lien du fichier à télécharger pour les défis sans conteneur (Crypto, Forensic)';
COMMENT ON COLUMN instance.port            IS 'Port publié sur la VM2 (plage 31000+), vers lequel Traefik route le trafic du joueur';
COMMENT ON COLUMN instance.date_expiration IS 'Timeout : le backend détruit le conteneur une fois cette date passée';

COMMIT;
