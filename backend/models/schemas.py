from datetime import datetime
from typing import Annotated, Any, Dict, List, Optional
from pydantic import BaseModel, ConfigDict, Field, model_validator

# Format d'email tolerant pour les domaines internes/locaux (ex: ctf.local, u-picardie.fr)
EmailField = Annotated[
    str,
    Field(
        ...,
        pattern=r"^[a-zA-Z0-9_.+-]+@[a-zA-Z0-9-]+\.[a-zA-Z0-9-.]+$",
        examples=["joueur@ctf.local", "etudiant@u-picardie.fr"],
    ),
]


# ==============================================================================
# Schemas UTILISATEUR & AUTHENTIFICATION
# ==============================================================================

class UserBase(BaseModel):
    pseudo: str = Field(..., min_length=3, max_length=50, examples=["cybershark"])
    email: EmailField


class UserCreate(BaseModel):
    pseudo: Optional[str] = Field(None, min_length=3, max_length=50, examples=["cybershark"])
    username: Optional[str] = Field(None, min_length=3, max_length=50, examples=["cybershark"])
    email: EmailField
    mot_de_passe: Optional[str] = Field(None, min_length=8, max_length=100, examples=["M0tDeP@sseSecurise"])
    password: Optional[str] = Field(None, min_length=8, max_length=100, examples=["M0tDeP@sseSecurise"])
    confirm_password: Optional[str] = Field(None, max_length=100, examples=["M0tDeP@sseSecurise"])
    confirmPassword: Optional[str] = Field(None, max_length=100, examples=["M0tDeP@sseSecurise"])
    password_confirmation: Optional[str] = Field(None, max_length=100, examples=["M0tDeP@sseSecurise"])
    confirmation_mot_de_passe: Optional[str] = Field(None, max_length=100, examples=["M0tDeP@sseSecurise"])
    mot_de_passe_confirmation: Optional[str] = Field(None, max_length=100, examples=["M0tDeP@sseSecurise"])

    @model_validator(mode="after")
    def reconcile_fields(self):
        # Supporte a la fois pseudo (MLD) et username (Frontend)
        if not self.pseudo and not self.username:
            raise ValueError("Le pseudo (ou username) est requis.")
        if not self.pseudo:
            self.pseudo = self.username

        # Supporte a la fois mot_de_passe (MLD) et password (Frontend)
        if not self.mot_de_passe and not self.password:
            raise ValueError("Le mot de passe (ou password) est requis.")
        if not self.mot_de_passe:
            self.mot_de_passe = self.password

        # Verification serveur de la confirmation du mot de passe (multi-alias FR/EN)
        confirmations = [
            val
            for val in (
                self.confirmation_mot_de_passe,
                self.mot_de_passe_confirmation,
                self.confirm_password,
                self.confirmPassword,
                self.password_confirmation,
            )
            if val is not None
        ]
        for confirm_val in confirmations:
            if confirm_val != self.mot_de_passe:
                raise ValueError("Les deux mots de passe ne correspondent pas.")
        return self


class UserLogin(BaseModel):
    email: EmailField
    mot_de_passe: Optional[str] = None
    password: Optional[str] = None

    @model_validator(mode="after")
    def reconcile_password(self):
        if not self.mot_de_passe and not self.password:
            raise ValueError("Le mot de passe (mot_de_passe ou password) est requis.")
        if not self.mot_de_passe:
            self.mot_de_passe = self.password
        return self


class UserUpdate(BaseModel):
    pseudo: Optional[str] = Field(None, min_length=3, max_length=50)
    email: Optional[str] = Field(None, pattern=r"^[a-zA-Z0-9_.+-]+@[a-zA-Z0-9-]+\.[a-zA-Z0-9-.]+$")
    role: Optional[str] = Field(None, pattern=r"^(joueur|admin)$")


class UserResponse(UserBase):
    id_utilisateur: int
    username: Optional[str] = None
    role: str
    date_inscription: datetime
    joined_at: Optional[str] = None
    score: int = 0
    rank: Optional[int] = None
    rang: Optional[int] = None
    est_banni: bool = False
    is_banned: bool = False
    bio: Optional[str] = None
    avatar_url: Optional[str] = None
    github_url: Optional[str] = None
    discord_pseudo: Optional[str] = None
    totp_actif: bool = False
    totp_enabled: bool = False
    totp_setup_required: bool = False
    solved_challenges: List[Dict[str, Any]] = []

    model_config = ConfigDict(from_attributes=True)

    @model_validator(mode="after")
    def sync_banned_fields(self):
        if not self.username:
            self.username = self.pseudo
        if self.rang is not None and self.rank is None:
            self.rank = self.rang
        elif self.rank is not None and self.rang is None:
            self.rang = self.rank
        if self.est_banni and not self.is_banned:
            self.is_banned = self.est_banni
        elif self.is_banned and not self.est_banni:
            self.est_banni = self.is_banned
        if self.totp_actif and not self.totp_enabled:
            self.totp_enabled = True
        elif self.totp_enabled and not self.totp_actif:
            self.totp_actif = True
        return self


class Token(BaseModel):
    access_token: str
    token_type: str = "bearer"
    requires_2fa: bool = False
    role: str
    id_utilisateur: int
    pseudo: str
    user: Optional[Dict[str, Any]] = None


class TwoFactorChallengeResponse(BaseModel):
    requires_2fa: bool = True
    temp_token: str
    expires_in: int = 300
    message: str = "Code de vérification TOTP requis."


class TwoFactorSetupResponse(BaseModel):
    secret: str
    otpauth_uri: str
    qr_code: str


class TwoFactorEnableRequest(BaseModel):
    code: str = Field(..., min_length=6, max_length=12, examples=["123456"])


class TwoFactorVerifyRequest(BaseModel):
    temp_token: str = Field(..., min_length=16)
    code: str = Field(..., min_length=6, max_length=12, examples=["123456"])


class TwoFactorDisableRequest(BaseModel):
    password: Optional[str] = None
    mot_de_passe: Optional[str] = None
    code: Optional[str] = Field(None, min_length=6, max_length=12, examples=["123456"])

    @model_validator(mode="after")
    def reconcile_password(self):
        if not self.password and not self.mot_de_passe:
            raise ValueError("Le mot de passe (password ou mot_de_passe) est requis.")
        if not self.password:
            self.password = self.mot_de_passe
        return self


class TwoFactorStatusResponse(BaseModel):
    totp_actif: bool
    totp_enabled: bool
    message: str


class PasswordResetTotpRequest(BaseModel):
    email: EmailField
    code: str = Field(..., min_length=6, max_length=12, examples=["123456"])
    new_password: Optional[str] = Field(None, min_length=8, max_length=100)
    nouveau_mot_de_passe: Optional[str] = Field(None, min_length=8, max_length=100)
    confirm_password: Optional[str] = Field(None, max_length=100)
    confirmPassword: Optional[str] = Field(None, max_length=100)
    confirmation_mot_de_passe: Optional[str] = Field(None, max_length=100)

    @model_validator(mode="after")
    def validate_new_password(self):
        if not self.new_password and not self.nouveau_mot_de_passe:
            raise ValueError("Le nouveau mot de passe est requis (minimum 8 caractères).")
        if not self.new_password:
            self.new_password = self.nouveau_mot_de_passe

        confirmations = [
            val
            for val in (
                self.confirmation_mot_de_passe,
                self.confirm_password,
                self.confirmPassword,
            )
            if val is not None
        ]
        if not confirmations:
            raise ValueError("La confirmation du nouveau mot de passe est requise.")
        for confirm_val in confirmations:
            if confirm_val != self.new_password:
                raise ValueError("Les deux mots de passe ne correspondent pas.")
        return self


class PasswordResetResponse(BaseModel):
    message: str


class TokenPayload(BaseModel):
    sub: str
    role: str
    exp: Optional[int] = None


# ==============================================================================
# Schemas CHALLENGE
# ==============================================================================

class ChallengeCreate(BaseModel):
    titre: Optional[str] = None
    title: Optional[str] = None
    description: str
    categorie: Optional[str] = None
    category: Optional[str] = None
    difficulte: Optional[int] = None
    difficulty: Optional[int] = None
    points: int = Field(..., gt=0)
    flag_attendu: Optional[str] = None
    flag: Optional[str] = None
    type_flag: Optional[str] = None
    type_acces: Optional[str] = None
    accessType: Optional[str] = None
    fichier_url: Optional[str] = None
    fileUrl: Optional[str] = None
    image_docker: Optional[str] = None
    dockerImage: Optional[str] = None
    duree_instance_min: Optional[int] = None
    timeout_minutes: Optional[int] = None
    timeoutMinutes: Optional[int] = None
    est_actif: Optional[bool] = None
    is_active: Optional[bool] = None
    isActive: Optional[bool] = None

    @model_validator(mode="after")
    def reconcile_challenge_fields(self):
        if not self.titre and not self.title:
            raise ValueError("Le titre (ou title) est obligatoire.")
        self.titre = self.titre or self.title

        if not self.categorie and not self.category:
            raise ValueError("La categorie (ou category) est obligatoire.")
        self.categorie = self.categorie or self.category

        self.difficulte = self.difficulte or self.difficulty or 1
        if self.difficulte < 1 or self.difficulte > 5:
            raise ValueError("La difficulte doit etre comprise entre 1 et 5.")

        self.flag_attendu = self.flag_attendu or self.flag
        self.image_docker = self.image_docker or self.dockerImage
        self.type_acces = (self.type_acces or self.accessType or ("web" if self.categorie.lower() == "web" else "fichier")).lower()
        self.fichier_url = self.fichier_url or self.fileUrl
        self.duree_instance_min = self.duree_instance_min or self.timeout_minutes or self.timeoutMinutes or 60

        if self.est_actif is None:
            if self.is_active is not None:
                self.est_actif = self.is_active
            elif self.isActive is not None:
                self.est_actif = self.isActive
            else:
                self.est_actif = True

        if not self.type_flag:
            self.type_flag = "dynamique" if self.type_acces == "web" else "statique"

        if self.type_flag == "statique" and not self.flag_attendu:
            raise ValueError("Le flag attendu (ou flag) est obligatoire pour un défi statique.")
        if self.type_acces in ("web", "vpn") and not self.image_docker:
            raise ValueError("L'image Docker (ou dockerImage) est obligatoire pour un défi conteneurisé.")
        if self.type_acces == "fichier" and not self.fichier_url:
            raise ValueError("L'URL de fichier (fichier_url) est obligatoire pour un défi de type fichier.")
        return self


class ChallengeUpdate(BaseModel):
    titre: Optional[str] = None
    title: Optional[str] = None
    description: Optional[str] = None
    categorie: Optional[str] = None
    category: Optional[str] = None
    difficulte: Optional[int] = None
    difficulty: Optional[int] = None
    points: Optional[int] = None
    flag_attendu: Optional[str] = None
    flag: Optional[str] = None
    type_acces: Optional[str] = None
    fichier_url: Optional[str] = None
    image_docker: Optional[str] = None
    dockerImage: Optional[str] = None
    duree_instance_min: Optional[int] = None
    timeout_minutes: Optional[int] = None
    timeoutMinutes: Optional[int] = None
    est_actif: Optional[bool] = None
    is_active: Optional[bool] = None
    isActive: Optional[bool] = None

    @model_validator(mode="after")
    def reconcile_update_fields(self):
        if self.title and not self.titre:
            self.titre = self.title
        if self.category and not self.categorie:
            self.categorie = self.category
        if self.difficulty and not self.difficulte:
            self.difficulte = self.difficulty
        if self.flag and not self.flag_attendu:
            self.flag_attendu = self.flag
        if self.dockerImage and not self.image_docker:
            self.image_docker = self.dockerImage
        if self.duree_instance_min is None:
            self.duree_instance_min = self.timeout_minutes or self.timeoutMinutes
        if self.est_actif is None:
            if self.is_active is not None:
                self.est_actif = self.is_active
            elif self.isActive is not None:
                self.est_actif = self.isActive
        return self


class ChallengeBase(BaseModel):
    titre: str
    description: str
    categorie: str
    difficulte: int
    points: int
    type_acces: str = "web"
    type_flag: str = "statique"
    fichier_url: Optional[str] = None


class ChallengePublic(ChallengeBase):
    """Schema destine aux joueurs (masque le flag et l'image Docker)."""
    id_challenge: int
    est_resolu: bool = False
    est_actif: bool = True
    nb_resolus: int = 0

    model_config = ConfigDict(from_attributes=True)


class ChallengeAdmin(ChallengeBase):
    """Schema complet reserve au back-office administrateur."""
    id_challenge: int
    flag_hash: Optional[str] = None
    image_docker: Optional[str] = None
    port_interne: int = 80
    duree_instance_min: int = 60
    ram_max_mo: int = 256
    cpu_max: float = 0.50
    est_actif: bool = True

    model_config = ConfigDict(from_attributes=True)


# ==============================================================================
# Schemas ADMINISTRATION & ANALYTICS (CdC section 3.3)
# ==============================================================================

class AdminUserResponse(BaseModel):
    id_utilisateur: int
    pseudo: str
    email: str
    role: str
    date_inscription: datetime
    score_total: int = 0
    nb_resolutions: int = 0
    instances_actives: int = 0
    is_banned: bool = False

    model_config = ConfigDict(from_attributes=True)


class AdminUserResetPassword(BaseModel):
    nouveau_mot_de_passe: str = Field(..., min_length=8, max_length=100)


class AdminUserUpdateRole(BaseModel):
    role: str = Field(..., pattern=r"^(joueur|admin)$")


class AdminInfrastructureContainer(BaseModel):
    id_instance: int
    id_utilisateur: int
    pseudo_joueur: str
    id_challenge: int
    titre_challenge: str
    url_cible: str
    duree_ecoulee_secondes: int
    temps_restant_secondes: int
    statut: str


class AdminInfrastructureStats(BaseModel):
    total_conteneurs_actifs: int
    limite_max_conseillee: int = 30
    memoire_allouee_estimee_mo: int
    cpu_alloue_estime: float
    orchestrateur_mode: str
    instances_actives: List[AdminInfrastructureContainer]


class ChallengeAnalyticsItem(BaseModel):
    id_challenge: int
    titre: str
    categorie: str
    difficulte: int
    points: int
    total_resolutions: int
    taux_completion_pourcent: float
    temps_moyen_resolution_secondes: Optional[int] = None


class SuspiciousActivityAlert(BaseModel):
    id_utilisateur: int
    pseudo: str
    id_challenge: int
    titre_challenge: str
    nb_echecs_recents: int
    niveau_gravite: str  # "moyen" | "eleve" | "critique"
    message: str
    derniere_tentative: datetime


class AdminAnalyticsResponse(BaseModel):
    total_inscrits: int
    total_soumissions: int
    total_flags_valides: int
    taux_succes_global_pourcent: float
    challenges_stats: List[ChallengeAnalyticsItem]
    alertes_triche_bruteforce: List[SuspiciousActivityAlert]


# ==============================================================================
# Schemas INSTANCE DOCKER
# ==============================================================================

class InstanceCreate(BaseModel):
    id_challenge: int


class InstanceResponse(BaseModel):
    id_instance: int
    id_utilisateur: int
    id_challenge: int
    url_cible: Optional[str] = None
    container_id: Optional[str] = None
    port: Optional[int] = None
    date_lancement: datetime
    date_expiration: Optional[datetime] = None
    statut: str
    temps_restant_secondes: Optional[int] = None

    model_config = ConfigDict(from_attributes=True)


# ==============================================================================
# Schemas SOUMISSION & VALIDATION DE FLAG
# ==============================================================================

class SoumissionCreate(BaseModel):
    id_challenge: int
    flag_soumis: str = Field(..., min_length=5, max_length=255)


class SoumissionResponse(BaseModel):
    id_soumission: int
    id_challenge: int
    est_valide: bool
    date_soumission: datetime
    message: str
    points_gagnes: int = 0
    est_first_blood: bool = False

    model_config = ConfigDict(from_attributes=True)


# ==============================================================================
# Schemas BADGE & CLASSEMENT (SCOREBOARD)
# ==============================================================================

class BadgeResponse(BaseModel):
    id_badge: int
    nom_badge: str
    seuil_points: int
    debloque: bool = False
    date_obtention: Optional[datetime] = None

    model_config = ConfigDict(from_attributes=True)


class ScoreboardEntry(BaseModel):
    rang: int
    id_utilisateur: int
    pseudo: str
    score_total: int
    nb_resolutions: int
    dernier_flag_date: Optional[datetime] = None
    badges: List[str] = []

    model_config = ConfigDict(from_attributes=True)
