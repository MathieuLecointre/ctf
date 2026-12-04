from typing import Any, List
from fastapi import APIRouter, Depends, Query
from sqlalchemy import func, select, text
from sqlalchemy.ext.asyncio import AsyncSession

from backend.core.database import get_db
from backend.models.db_models import (
    Badge,
    Challenge,
    ObtentionBadge,
    Soumission,
    Utilisateur,
)

router = APIRouter(tags=["Scoreboard"])


@router.get(
    "/scoreboard",
    summary="Classement général en direct"
)
async def get_scoreboard(db: AsyncSession = Depends(get_db)) -> Any:
    """
    Retourne le classement général des joueurs :
    - Utilise la vue SQL v_scoreboard de PostgreSQL (RG3, First Blood, déduction indices, ajustements admin).
    - En cas d'environnement de test (ex: SQLite sans vues PG), bascule sur un fallback ORM propre.
    """
    try:
        query = text("""
            SELECT s.rang, s.id_utilisateur, s.pseudo, s.score, s.nb_resolus, s.nb_defis_total, s.derniere_validation
            FROM v_scoreboard s
            ORDER BY s.rang ASC
        """)
        res = await db.execute(query)
        rows = res.fetchall()

        # Récupération des badges par utilisateur
        badges_res = await db.execute(text("""
            SELECT o.id_utilisateur, b.nom_badge
            FROM obtention_badge o
            JOIN badge b ON b.id_badge = o.id_badge
        """))
        badges_map = {}
        for uid, bnom in badges_res.fetchall():
            badges_map.setdefault(uid, []).append(bnom)

        scoreboard_list = []
        for r in rows:
            uid = r[1]
            scoreboard_list.append({
                "rang": r[0],
                "rank": r[0],
                "id_utilisateur": uid,
                "id": uid,
                "pseudo": r[2],
                "username": r[2],
                "score": r[3],
                "score_total": r[3],
                "nb_resolus": r[4],
                "nb_resolutions": r[4],
                "nb_defis_total": r[5],
                "derniere_validation": r[6],
                "last_flag_date": r[6],
                "badges": badges_map.get(uid, [])
            })
        return scoreboard_list

    except Exception:
        # Fallback ORM (pour SQLite lors des tests unitaires)
        users_query = select(Utilisateur).where(Utilisateur.role != "admin", Utilisateur.est_banni == False)
        users = (await db.execute(users_query)).scalars().all()

        scoreboard_list = []
        for user in users:
            score_query = (
                select(
                    func.coalesce(func.sum(Soumission.points_attribues), 0),
                    func.count(func.distinct(Soumission.id_challenge)),
                    func.max(Soumission.date_soumission)
                )
                .where(
                    Soumission.id_utilisateur == user.id_utilisateur,
                    Soumission.est_valide == True
                )
            )
            score_res = (await db.execute(score_query)).one()
            user_score = score_res[0] or 0
            solves_count = score_res[1] or 0
            last_solve = score_res[2]

            badges_query = (
                select(Badge.nom_badge)
                .join(ObtentionBadge, Badge.id_badge == ObtentionBadge.id_badge)
                .where(ObtentionBadge.id_utilisateur == user.id_utilisateur)
            )
            user_badges = (await db.execute(badges_query)).scalars().all()

            scoreboard_list.append({
                "id_utilisateur": user.id_utilisateur,
                "id": user.id_utilisateur,
                "username": user.pseudo,
                "pseudo": user.pseudo,
                "score": user_score,
                "score_total": user_score,
                "nb_resolus": solves_count,
                "nb_resolutions": solves_count,
                "last_flag_date": last_solve,
                "badges": list(user_badges),
            })

        scoreboard_list.sort(
            key=lambda x: (x["score"], -(x["last_flag_date"].timestamp() if x["last_flag_date"] else 0)),
            reverse=True
        )

        for rank, entry in enumerate(scoreboard_list, 1):
            entry["rank"] = rank
            entry["rang"] = rank

        return scoreboard_list


@router.get(
    "/scoreboard/semaine",
    summary="Classement hebdomadaire (vue v_scoreboard_semaine)"
)
async def get_scoreboard_weekly(db: AsyncSession = Depends(get_db)) -> Any:
    """Retourne le classement de la semaine courante (du lundi au dimanche)."""
    try:
        query = text("""
            SELECT rang, id_utilisateur, pseudo, points_semaine, nb_resolus_semaine
            FROM v_scoreboard_semaine
            ORDER BY rang ASC
        """)
        res = await db.execute(query)
        rows = res.fetchall()
        return [{
            "rang": r[0],
            "rank": r[0],
            "id_utilisateur": r[1],
            "pseudo": r[2],
            "username": r[2],
            "points_semaine": r[3],
            "nb_resolus_semaine": r[4]
        } for r in rows]
    except Exception:
        return []


@router.get(
    "/scoreboard/live",
    summary="Flux d'activité récent en direct (vue v_activite_recente)"
)
async def get_live_activity(
    limit: int = Query(15, ge=1, le=100),
    db: AsyncSession = Depends(get_db)
) -> Any:
    """Retourne les dernières validations enregistrées sur la plateforme."""
    try:
        query = text("""
            SELECT date_soumission, id_utilisateur, pseudo, id_challenge, titre, categorie, points_attribues
            FROM v_activite_recente
            ORDER BY date_soumission DESC
            LIMIT :limit
        """)
        res = await db.execute(query, {"limit": limit})
        rows = res.fetchall()
        return [{
            "date": r[0],
            "id_utilisateur": r[1],
            "pseudo": r[2],
            "id_challenge": r[3],
            "titre": r[4],
            "categorie": r[5],
            "points": r[6]
        } for r in rows]
    except Exception:
        return []
