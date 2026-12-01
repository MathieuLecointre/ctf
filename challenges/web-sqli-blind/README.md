# Défi CTF : SQL Injection — Blind (Boolean & Time-Based)

* **Catégorie** : Web - Injection
* **Difficulté** : Intermédiaire (3 / 5)
* **Points** : 150 pts
* **Image Docker** : `ctf/web-sqli-blind:1.0`
* **Port interne** : `8080` (non-root)
* **Flag** : Dynamique (injecté via la variable d'environnement `FLAG` au démarrage du conteneur)

---

## 1. Contexte du Défi
Le portail d'annuaire interne `SecuVault Directory` propose une fonctionnalité de vérification d'existence de compte étudiant / enseignant.
Le service interroge une base SQLite pour savoir si le compte est actif.

## 2. Vulnérabilité
La requête SQL exécutée dans `/api/check_user` concatène directement la valeur saisie dans `username` :
```python
query = f"SELECT id, username, email FROM users WHERE username = '{username}' AND is_active = 1"
```

Comme aucune erreur SQL détaillée n'est retournée, l'injection doit être exploitée en **aveugle (Blind SQLi)** à l'aide de l'inférence booléenne :
- Si la condition injectée est **VRAIE**, l'API répond `{"exists": true}`.
- Si la condition injectée est **FAUSSE**, l'API répond `{"exists": false}`.

## 3. Méthodologie d'Exploitation
1. Découverte de la table secrète : `secret_vault` (colonne `flag`).
2. Payload booléen :
   ```sql
   nonexistent_user' OR (SELECT SUBSTR(flag, 1, 1) FROM secret_vault WHERE vault_name = 'vault_root_master') = 'C' --
   ```
3. Exécution du script automatisé `solution.py` :
   ```bash
   python solution.py http://localhost:8080
   ```

## 4. Remédiation
Utiliser des requêtes préparées avec des paramètres liés (paramètres `?` en SQLite) :
```python
cursor.execute("SELECT id, username, email FROM users WHERE username = ? AND is_active = 1", (username,))
```
