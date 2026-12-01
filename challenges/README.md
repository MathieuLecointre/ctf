# Répertoire des Défis CTF — Plateforme UPJV (SAE S5)

Ce répertoire contient les applications vulnérables conteneurisées pour la plateforme CTF.
Chaque défi Web est une application autonome exécutée en **utilisateur non-root (`appuser`)**, exposant un service web sur le port **8080** (durcissement gVisor + `cap_drop ALL` + `read_only=true` avec `tmpfs /tmp`), et lisant son flag dynamique HMAC depuis la variable d'environnement `FLAG` au démarrage.

---

## 📋 Répartition des Défis

### 🎯 Pack Ethan (4 défis — Injections & Server-Side)

| ID | Défi | Catégorie | Diff. | Pts | Image Docker | Port | Flag |
| :-: | :--- | :--- | :---: | :---: | :--- | :---: | :--- |
| 1 | **SQL Injection Blind** | Web | 3/5 | 150 | `ctf/web-sqli-blind:1.0` | 8080 | Dynamique HMAC (`FLAG` env) |
| 2 | **XSS Stockée (Bot Modérateur)** | Web | 2/5 | 100 | `ctf/web-xss-stored:1.0` | 8080 | Dynamique HMAC (`FLAG` env) |
| 3 | **Command Injection (PixMorph)** | Web | 3/5 | 150 | `ctf/web-cmdi-converter:1.0` | 8080 | Dynamique HMAC (`/flag.txt` runtime) |
| 4 | **Path Traversal (DocViewer)** | Web | 3/5 | 150 | `ctf/web-lfi-traversal:1.0` | 8080 | Dynamique HMAC (`/flag.txt` runtime) |

---

### 🎨 Pack Mathieu (3 défis — API, Tokens & Réseau Web)

| ID | Défi | Catégorie | Diff. | Pts | Image Docker | Port | Flag |
| :-: | :--- | :--- | :---: | :---: | :--- | :---: | :--- |
| 5 | **IDOR Profile** | Web | 1/5 | 50 | `ctf/web-idor-profile:1.0` | 8080 | Dynamique HMAC / API |
| 6 | **SSRF Metadata** | Web | 4/5 | 200 | `ctf/web-ssrf-metadata:1.0` | 8080 | Dynamique HMAC |
| 7 | **JWT Key Confusion** | Web | 5/5 | 300 | `ctf/web-jwt-bypass:1.0` | 8080 | Dynamique HMAC |

---

## 🛠️ Instructions pour Builder les Images Docker (VM 2 — Hamza)

Sur la VM 2, nos règles bloquent toute sortie internet des conteneurs ; utiliser `--network=host` pour le build :

```bash
docker build --network=host -t ctf/web-sqli-blind:1.0 challenges/web-sqli-blind/
docker build --network=host -t ctf/web-xss-stored:1.0 challenges/web-xss-stored/
docker build --network=host -t ctf/web-cmdi-converter:1.0 challenges/web-cmdi-converter/
docker build --network=host -t ctf/web-lfi-traversal:1.0 challenges/web-lfi-traversal/
docker build --network=host -t ctf/web-idor-profile:1.0 challenges/web-idor-profile/
```

---

## 🧪 Tests Automatisés

Pour valider l'ensemble des défis en une seule commande :

```bash
python challenges/test_all_challenges.py
```
