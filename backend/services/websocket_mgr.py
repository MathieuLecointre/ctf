import asyncio
from datetime import datetime
import json
import logging
import time
from typing import Dict, List, Optional
from fastapi import WebSocket
import redis.asyncio as aioredis

from backend.core.config import settings

logger = logging.getLogger(__name__)


class ConnectionManager:
    """
    Gestionnaire des connexions WebSocket pour le Scoreboard en temps reel.
    Diffuse instantanement les mises a jour de score a tous les clients connectes.
    Supporte Redis Pub/Sub pour une scalabilite multi-workers.
    """

    def __init__(self):
        self.active_connections: List[WebSocket] = []
        self._redis_client: Optional[aioredis.Redis] = None
        self._pubsub_task: Optional[asyncio.Task] = None

    async def connect(self, websocket: WebSocket):
        """Accepte et enregistre une nouvelle connexion WebSocket."""
        await websocket.accept()
        self.active_connections.append(websocket)
        logger.info(f"Nouveau client connecte au scoreboard. Total : {len(self.active_connections)}")

    def disconnect(self, websocket: WebSocket):
        """Retire une connexion fermee."""
        if websocket in self.active_connections:
            self.active_connections.remove(websocket)
            logger.info(f"Client deconnecte du scoreboard. Total restant : {len(self.active_connections)}")

    async def broadcast_json(self, data: Dict):
        """Diffuse un message JSON a tous les clients WebSockets actuellement connectes."""
        if not self.active_connections:
            return

        dead_connections = []
        for connection in self.active_connections:
            try:
                await connection.send_json(data)
            except Exception as e:
                logger.warning(f"Erreur envoi WebSocket, marquage pour deconnexion : {e}")
                dead_connections.append(connection)

        for dead in dead_connections:
            self.disconnect(dead)

    async def notify_score_update(self, scoreboard_data: List[Dict]):
        """Notifie l'ensemble des navigateurs d'une mise a jour du tableau des scores."""
        message = {
            "type": "SCOREBOARD_UPDATE",
            "data": scoreboard_data
        }
        await self.broadcast_json(message)

    async def notify_flag_solved(
        self,
        username: str,
        challenge_title: str,
        points: int,
        is_first_blood: bool = False
    ):
        """
        Diffuse les evenements en temps reel conformes a wsService.js de Mathieu :
        1. NOTIFICATION (Toast de notification live pour tous les connectes)
        2. SCORE_UPDATE (Mise a jour instantanee du score du joueur)
        """
        now_str = datetime.now().strftime("%H:%M:%S")

        # 1. Evenement NOTIFICATION
        notif_cat = "FIRST_BLOOD" if is_first_blood else "FLAG_SOLVED"
        notif_title = "🩸 FIRST BLOOD !" if is_first_blood else "FLAG VALIDÉ"
        notif_msg = (
            f'{username} vient de débloquer le premier sang sur "{challenge_title}" (+{points} pts) !'
            if is_first_blood
            else f'{username} a résolu "{challenge_title}" (+{points} pts).'
        )

        await self.broadcast_json({
            "type": "NOTIFICATION",
            "data": {
                "id": int(time.time() * 1000),
                "category": notif_cat,
                "title": notif_title,
                "message": notif_msg,
                "player": username,
                "challenge": challenge_title,
                "timestamp": now_str
            }
        })

        # 2. Evenement SCORE_UPDATE
        await self.broadcast_json({
            "type": "SCORE_UPDATE",
            "data": {
                "username": username,
                "pointsAdded": points,
                "challengeTitle": challenge_title,
                "timestamp": "À l'instant"
            }
        })


# Singleton
scoreboard_ws_manager = ConnectionManager()
