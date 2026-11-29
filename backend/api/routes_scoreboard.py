from typing import Any, List
from fastapi import APIRouter, Depends
from sqlalchemy import func, select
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
    summary="Classement general en direct"
)
async def get_scoreboard(db: AsyncSession = Depends(get_db)) -> Any:
    """
    Retourne le classement complet des joueurs ordonne par score decroissant.
    Inclut les badges obtenus et le nombre de defis resolus.
    """
    # 1. Recuperer tous les joueurs
    users_query = select(Utilisateur).where(Utilisateur.role != "admin")
    users = (await db.execute(users_query)).scalars().all()

    scoreboard_list = []
    for user in users:
        # Calcul des points des defis resolus
        score_query = (
            select(
                func.coalesce(func.sum(Challenge.points), 0),
                func.count(func.distinct(Soumission.id_challenge)),
                func.max(Soumission.date_soumission)
            )
            .select_from(Soumission)
            .join(Challenge, Soumission.id_challenge == Challenge.id_challenge)
            .where(
                Soumission.id_utilisateur == user.id_utilisateur,
                Soumission.est_valide == True
            )
        )
        score_res = (await db.execute(score_query)).one()
        user_score = score_res[0] or 0
        solves_count = score_res[1] or 0
        last_solve = score_res[2]

        # Recuperer les badges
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
            "nb_resolutions": solves_count,
            "last_flag_date": last_solve,
            "badges": list(user_badges),
        })

    # Tri par score decroissant, puis date du dernier flag
    scoreboard_list.sort(
        key=lambda x: (x["score"], -(x["last_flag_date"].timestamp() if x["last_flag_date"] else 0)),
        reverse=True
    )

    # Attribution des rangs
    for rank, entry in enumerate(scoreboard_list, 1):
        entry["rank"] = rank
        entry["rang"] = rank

    return scoreboard_list
