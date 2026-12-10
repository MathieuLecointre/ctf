from datetime import date, datetime
from typing import List, Optional
from sqlalchemy import (
    BigInteger,
    Boolean,
    CheckConstraint,
    Date,
    DateTime,
    ForeignKey,
    Integer,
    Numeric,
    String,
    Text,
    func,
)
from sqlalchemy.dialects.postgresql import INET
from sqlalchemy.orm import Mapped, mapped_column, relationship

from backend.core.database import Base


# =============================================================================
# 1. CATEGORIE
# =============================================================================
class Categorie(Base):
    """
    Table CATEGORIE : référentiel des catégories (Web, Réseau, Crypto, Système, Forensic).
    """
    __tablename__ = "categorie"

    id_categorie: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    nom: Mapped[str] = mapped_column(String(50), unique=True, nullable=False)
    couleur: Mapped[str] = mapped_column(String(7), nullable=False, default="#7ec8ff")
    icone: Mapped[Optional[str]] = mapped_column(String(50), nullable=True)

    # Relations
    challenges: Mapped[List["Challenge"]] = relationship(
        "Challenge", back_populates="categorie_rel"
    )
    badges: Mapped[List["Badge"]] = relationship(
        "Badge", back_populates="categorie_rel"
    )

    def __repr__(self) -> str:
        return f"<Categorie id={self.id_categorie} nom='{self.nom}'>"


# =============================================================================
# 2. UTILISATEUR
# =============================================================================
class Utilisateur(Base):
    """
    Table UTILISATEUR : joueurs et administrateurs.
    Conforme au schéma PostgreSQL 16 v1.4 d'Abdellah (AGEA).
    """
    __tablename__ = "utilisateur"

    id_utilisateur: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    pseudo: Mapped[str] = mapped_column(String(50), unique=True, nullable=False, index=True)
    email: Mapped[str] = mapped_column(String(255), unique=True, nullable=False, index=True)
    mot_de_passe_hash: Mapped[str] = mapped_column(String(255), nullable=False)
    role: Mapped[str] = mapped_column(
        String(20),
        CheckConstraint("role IN ('joueur', 'admin')", name="ck_utilisateur_role"),
        nullable=False,
        default="joueur"
    )
    date_inscription: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        nullable=False,
        server_default=func.now()
    )
    date_derniere_connexion: Mapped[Optional[datetime]] = mapped_column(
        DateTime(timezone=True),
        nullable=True
    )
    est_banni: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    date_bannissement: Mapped[Optional[datetime]] = mapped_column(
        DateTime(timezone=True),
        nullable=True
    )
    motif_bannissement: Mapped[Optional[str]] = mapped_column(String(255), nullable=True)
    bio: Mapped[Optional[str]] = mapped_column(String(500), nullable=True)
    avatar_url: Mapped[Optional[str]] = mapped_column(String(255), nullable=True)
    github_url: Mapped[Optional[str]] = mapped_column(String(255), nullable=True)
    discord_pseudo: Mapped[Optional[str]] = mapped_column(String(50), nullable=True)
    x_url: Mapped[Optional[str]] = mapped_column(String(255), nullable=True)
    totp_secret_chiffre: Mapped[Optional[str]] = mapped_column(String(255), nullable=True)
    totp_actif: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)

    # Relations
    instances: Mapped[List["Instance"]] = relationship(
        "Instance", back_populates="utilisateur", cascade="all, delete-orphan"
    )
    soumissions: Mapped[List["Soumission"]] = relationship(
        "Soumission", back_populates="utilisateur", cascade="all, delete-orphan"
    )
    obtentions_badges: Mapped[List["ObtentionBadge"]] = relationship(
        "ObtentionBadge", back_populates="utilisateur", cascade="all, delete-orphan"
    )
    indices_debloques: Mapped[List["IndiceDebloque"]] = relationship(
        "IndiceDebloque", back_populates="utilisateur", cascade="all, delete-orphan"
    )

    def __repr__(self) -> str:
        return f"<Utilisateur id={self.id_utilisateur} pseudo='{self.pseudo}' role='{self.role}' banni={self.est_banni}>"


# =============================================================================
# 3. CHALLENGE
# =============================================================================
class Challenge(Base):
    """
    Table CHALLENGE : catalogue des épreuves CTF (web conteneurisé, fichier ou VPN).
    """
    __tablename__ = "challenge"

    id_challenge: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    titre: Mapped[str] = mapped_column(String(100), unique=True, nullable=False)
    description: Mapped[str] = mapped_column(Text, nullable=False)
    id_categorie: Mapped[int] = mapped_column(
        Integer, ForeignKey("categorie.id_categorie", ondelete="RESTRICT"), nullable=False, index=True
    )
    id_auteur: Mapped[Optional[int]] = mapped_column(
        Integer, ForeignKey("utilisateur.id_utilisateur", ondelete="SET NULL"), nullable=True
    )
    difficulte: Mapped[int] = mapped_column(
        Integer,
        CheckConstraint("difficulte >= 1 AND difficulte <= 5", name="ck_challenge_difficulte"),
        nullable=False
    )
    points: Mapped[int] = mapped_column(
        Integer,
        CheckConstraint("points > 0", name="ck_challenge_points"),
        nullable=False
    )
    type_flag: Mapped[str] = mapped_column(
        String(10),
        CheckConstraint("type_flag IN ('statique', 'dynamique')", name="ck_challenge_type_flag"),
        nullable=False,
        default="statique"
    )
    flag_hash: Mapped[Optional[str]] = mapped_column(String(64), nullable=True)
    image_docker: Mapped[Optional[str]] = mapped_column(String(150), nullable=True)
    type_acces: Mapped[str] = mapped_column(
        String(10),
        CheckConstraint("type_acces IN ('web', 'fichier', 'vpn')", name="ck_challenge_type_acces"),
        nullable=False,
        default="web"
    )
    fichier_url: Mapped[Optional[str]] = mapped_column(String(255), nullable=True)
    port_interne: Mapped[int] = mapped_column(Integer, nullable=False, default=8080)
    duree_instance_min: Mapped[int] = mapped_column(
        Integer,
        CheckConstraint("duree_instance_min >= 5 AND duree_instance_min <= 180", name="ck_challenge_duree"),
        nullable=False,
        default=60
    )
    ram_max_mo: Mapped[int] = mapped_column(Integer, nullable=False, default=256)
    cpu_max: Mapped[float] = mapped_column(Numeric(3, 2), nullable=False, default=0.50)
    est_actif: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    date_creation: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        nullable=False,
        server_default=func.now()
    )
    date_modification: Mapped[Optional[datetime]] = mapped_column(
        DateTime(timezone=True),
        nullable=True
    )

    # Relations
    categorie_rel: Mapped["Categorie"] = relationship("Categorie", back_populates="challenges", lazy="selectin")
    auteur: Mapped[Optional["Utilisateur"]] = relationship("Utilisateur")
    instances: Mapped[List["Instance"]] = relationship(
        "Instance", back_populates="challenge", cascade="all, delete-orphan"
    )
    soumissions: Mapped[List["Soumission"]] = relationship(
        "Soumission", back_populates="challenge", cascade="all, delete-orphan"
    )
    indices: Mapped[List["Indice"]] = relationship(
        "Indice", back_populates="challenge", cascade="all, delete-orphan"
    )

    # Propriété de compatibilité pour le code existant qui attend `challenge.categorie`
    @property
    def categorie(self) -> str:
        return self.categorie_rel.nom if self.categorie_rel else ""

    def __repr__(self) -> str:
        return f"<Challenge id={self.id_challenge} titre='{self.titre}' points={self.points} type_flag='{self.type_flag}'>"


# =============================================================================
# 4. INSTANCE
# =============================================================================
class Instance(Base):
    """
    Table INSTANCE : cycle de vie des conteneurs isolés (création, en_ligne, arrêtée, expirée, erreur).
    """
    __tablename__ = "instance"

    id_instance: Mapped[int] = mapped_column(BigInteger, primary_key=True, autoincrement=True)
    id_utilisateur: Mapped[int] = mapped_column(
        Integer, ForeignKey("utilisateur.id_utilisateur", ondelete="RESTRICT"), nullable=False, index=True
    )
    id_challenge: Mapped[int] = mapped_column(
        Integer, ForeignKey("challenge.id_challenge", ondelete="RESTRICT"), nullable=False, index=True
    )
    container_id: Mapped[Optional[str]] = mapped_column(String(64), nullable=True)
    url_cible: Mapped[Optional[str]] = mapped_column(String(255), nullable=True)
    port: Mapped[Optional[int]] = mapped_column(Integer, nullable=True)
    statut: Mapped[str] = mapped_column(
        String(20),
        CheckConstraint("statut IN ('creation', 'en_ligne', 'arretee', 'expiree', 'erreur')", name="ck_instance_statut"),
        nullable=False,
        default="creation"
    )
    date_lancement: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        nullable=False,
        server_default=func.now()
    )
    date_expiration: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        nullable=False
    )
    date_fin: Mapped[Optional[datetime]] = mapped_column(
        DateTime(timezone=True),
        nullable=True
    )

    # Relations
    utilisateur: Mapped["Utilisateur"] = relationship("Utilisateur", back_populates="instances")
    challenge: Mapped["Challenge"] = relationship("Challenge", back_populates="instances")

    def __repr__(self) -> str:
        return f"<Instance id={self.id_instance} user={self.id_utilisateur} chal={self.id_challenge} statut='{self.statut}'>"


# =============================================================================
# 5. SOUMISSION
# =============================================================================
class Soumission(Base):
    """
    Table SOUMISSION : journal immuable des tentatives de flags.
    points_attribues est calculé par le trigger trg_soumission_avant_insert().
    """
    __tablename__ = "soumission"

    id_soumission: Mapped[int] = mapped_column(BigInteger, primary_key=True, autoincrement=True)
    id_utilisateur: Mapped[int] = mapped_column(
        Integer, ForeignKey("utilisateur.id_utilisateur", ondelete="RESTRICT"), nullable=False, index=True
    )
    id_challenge: Mapped[int] = mapped_column(
        Integer, ForeignKey("challenge.id_challenge", ondelete="RESTRICT"), nullable=False, index=True
    )
    flag_soumis: Mapped[Optional[str]] = mapped_column(String(255), nullable=True)
    est_valide: Mapped[bool] = mapped_column(Boolean, nullable=False)
    points_attribues: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    date_soumission: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        nullable=False,
        server_default=func.now()
    )
    adresse_ip: Mapped[Optional[str]] = mapped_column(
        String(45).with_variant(INET, "postgresql"),
        nullable=True
    )

    # Relations
    utilisateur: Mapped["Utilisateur"] = relationship("Utilisateur", back_populates="soumissions")
    challenge: Mapped["Challenge"] = relationship("Challenge", back_populates="soumissions")

    def __repr__(self) -> str:
        return f"<Soumission id={self.id_soumission} user={self.id_utilisateur} chal={self.id_challenge} valide={self.est_valide} pts={self.points_attribues}>"


# =============================================================================
# 6. BADGE & OBTENTION_BADGE
# =============================================================================
class Badge(Base):
    """
    Table BADGE : récompenses débloquées automatiquement par trigger.
    """
    __tablename__ = "badge"

    id_badge: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    nom_badge: Mapped[str] = mapped_column(String(100), unique=True, nullable=False)
    description: Mapped[Optional[str]] = mapped_column(String(255), nullable=True)
    icone: Mapped[Optional[str]] = mapped_column(String(50), nullable=True)
    id_categorie: Mapped[Optional[int]] = mapped_column(
        Integer, ForeignKey("categorie.id_categorie", ondelete="CASCADE"), nullable=True
    )
    seuil_points: Mapped[int] = mapped_column(Integer, nullable=False, default=0)

    # Relations
    categorie_rel: Mapped[Optional["Categorie"]] = relationship("Categorie", back_populates="badges")
    obtentions: Mapped[List["ObtentionBadge"]] = relationship(
        "ObtentionBadge", back_populates="badge", cascade="all, delete-orphan"
    )

    def __repr__(self) -> str:
        return f"<Badge id={self.id_badge} nom='{self.nom_badge}' seuil={self.seuil_points}>"


class ObtentionBadge(Base):
    """
    Table OBTENTION_BADGE : association joueur / badge.
    """
    __tablename__ = "obtention_badge"

    id_utilisateur: Mapped[int] = mapped_column(
        Integer, ForeignKey("utilisateur.id_utilisateur", ondelete="CASCADE"), primary_key=True
    )
    id_badge: Mapped[int] = mapped_column(
        Integer, ForeignKey("badge.id_badge", ondelete="CASCADE"), primary_key=True
    )
    date_obtention: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        nullable=False,
        server_default=func.now()
    )

    # Relations
    utilisateur: Mapped["Utilisateur"] = relationship("Utilisateur", back_populates="obtentions_badges")
    badge: Mapped["Badge"] = relationship("Badge", back_populates="obtentions")

    def __repr__(self) -> str:
        return f"<ObtentionBadge user={self.id_utilisateur} badge={self.id_badge}>"


# =============================================================================
# 7. AJUSTEMENT_SCORE, INDICE, INDICE_DEBLOQUE, DEFI_DU_JOUR
# =============================================================================
class AjustementScore(Base):
    """
    Table AJUSTEMENT_SCORE : journal d'audit des corrections manuelles de score par l'administrateur.
    """
    __tablename__ = "ajustement_score"

    id_ajustement: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    id_utilisateur: Mapped[int] = mapped_column(
        Integer, ForeignKey("utilisateur.id_utilisateur", ondelete="RESTRICT"), nullable=False, index=True
    )
    id_admin: Mapped[int] = mapped_column(
        Integer, ForeignKey("utilisateur.id_utilisateur", ondelete="RESTRICT"), nullable=False
    )
    delta_points: Mapped[int] = mapped_column(Integer, nullable=False)
    motif: Mapped[str] = mapped_column(String(255), nullable=False)
    date_ajustement: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        nullable=False,
        server_default=func.now()
    )


class Indice(Base):
    """
    Table INDICE : indices progressifs déblocables contre des points.
    """
    __tablename__ = "indice"

    id_indice: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    id_challenge: Mapped[int] = mapped_column(
        Integer, ForeignKey("challenge.id_challenge", ondelete="CASCADE"), nullable=False
    )
    ordre: Mapped[int] = mapped_column(Integer, nullable=False)
    contenu: Mapped[str] = mapped_column(Text, nullable=False)
    cout_points: Mapped[int] = mapped_column(Integer, nullable=False, default=0)

    # Relations
    challenge: Mapped["Challenge"] = relationship("Challenge", back_populates="indices")
    deblocages: Mapped[List["IndiceDebloque"]] = relationship(
        "IndiceDebloque", back_populates="indice_rel", cascade="all, delete-orphan"
    )


class IndiceDebloque(Base):
    """
    Table INDICE_DEBLOQUE : association joueur / indice débloqué.
    """
    __tablename__ = "indice_debloque"

    id_utilisateur: Mapped[int] = mapped_column(
        Integer, ForeignKey("utilisateur.id_utilisateur", ondelete="CASCADE"), primary_key=True
    )
    id_indice: Mapped[int] = mapped_column(
        Integer, ForeignKey("indice.id_indice", ondelete="CASCADE"), primary_key=True
    )
    date_deblocage: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        nullable=False,
        server_default=func.now()
    )

    # Relations
    utilisateur: Mapped["Utilisateur"] = relationship("Utilisateur", back_populates="indices_debloques")
    indice_rel: Mapped["Indice"] = relationship("Indice", back_populates="deblocages")


class DefiDuJour(Base):
    """
    Table DEFI_DU_JOUR : défi mis en avant quotidiennement avec points bonus.
    """
    __tablename__ = "defi_du_jour"

    date_jour: Mapped[date] = mapped_column(Date, primary_key=True)
    id_challenge: Mapped[int] = mapped_column(
        Integer, ForeignKey("challenge.id_challenge", ondelete="CASCADE"), nullable=False
    )
    bonus_points: Mapped[int] = mapped_column(Integer, nullable=False, default=0)

    challenge: Mapped["Challenge"] = relationship("Challenge")
