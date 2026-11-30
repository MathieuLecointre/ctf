# UPJV — Portail Dossiers Étudiants (`ctf/web-idor-profile:1.0`)

Application web autonome FastAPI servant de support de TP (BUT 3) pour la revue de code et l'analyse du contrôle d'accès (IDOR / BOLA) dans les API REST.

## Build & Exécution locale (Docker)

```bash
# Construire l'image Docker
docker build -t ctf/web-idor-profile:1.0 .

# Lancer le conteneur localement avec injection dynamique du flag au runtime
docker run --rm --cap-drop=ALL -e FLAG="CTF{test_hmac_dyn}" -p 8001:8080 ctf/web-idor-profile:1.0
```

L'application est ensuite accessible sur `http://localhost:8001` (healthcheck sur `GET /health`).

---

## Vérification fonctionnelle

1. Ouvrir `http://localhost:8001/` et vérifier le chargement de la page de connexion.
2. Se connecter avec le compte de démonstration affiché :
   - **Email :** `etudiant@upjv.local`
   - **Mot de passe :** `etudiant2026`
3. Vérifier dans l'onglet Réseau (DevTools) que le tableau de bord appelle `GET /api/v1/students/1042/dossier` avec le cookie de session.
4. Vérifier que le endpoint `GET /health` retourne bien `{"status": "ok"}`.
5. Vérifier le comportement lors de la revue de code sur l'endpoint `GET /api/v1/students/{student_id}/dossier` (ex: accès au dossier `1001` contenant la chaîne de validation `CTF{1d0r_br0k3n_0bj3ct_l3v3l_4uth_2026}`).
