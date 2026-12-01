# UPJV — Portail Coffre-Fort Administratif (`ctf/web-jwt-bypass:1.0`)

Défi pédagogique FastAPI portant sur la validation permissive de jetons JWT (`alg: none`).

## Build & Exécution locale (conditions VM 2 — gVisor)

```bash
# Construire l'image Docker
docker build -t ctf/web-jwt-bypass:1.0 .

# Lancer le conteneur durci (non-root, read-only, cap-drop ALL, injection du flag au runtime)
docker run --rm --cap-drop=ALL --read-only --tmpfs /tmp:size=16m --memory=128m --pids-limit=128 -e FLAG="CTF{test_hmac_dyn}" -p 8002:8080 ctf/web-jwt-bypass:1.0
```

L'application est ensuite accessible sur `http://localhost:8002` (healthcheck sur `GET /health`).

---

## Vulnérabilité & Vérification rapide

1. Se connecter sur `http://localhost:8002/` avec le compte de démonstration :
   - **Email :** `stagiaire@upjv.local`
   - **Mot de passe :** `stagiaire2026`
2. Récupérer le cookie `access_token` (JWT signé en `HS256` avec le rôle `user`).
3. Le vérificateur JWT accepte les jetons déclarant `"alg": "none"` (insensible à la casse) en ignorant la vérification de signature.
4. Forger un jeton sans signature (`<header_b64>.<payload_b64>.`) avec :
   - Header : `{"alg":"none","typ":"JWT"}`
   - Payload : `{"sub":"admin@upjv.local","name":"Administrateur","role":"admin"}`
5. Envoyer la requête vers l'endpoint protégé :
   ```bash
   curl -H "Authorization: Bearer <TOKEN_ALG_NONE>" http://localhost:8002/api/v1/admin/vault
   ```
   L'API renvoie `200 OK` avec le `FLAG` injecté via la variable d'environnement.
