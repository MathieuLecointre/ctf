# Répertoire des Défis CTF — Plateforme UPJV (SAE S5)

Ce répertoire contient les applications vulnérables conteneurisées pour la plateforme CTF.
Chaque défi est une application autonome exposant un service web sur le port **80**, packagée avec un `Dockerfile`, un script d'exploitation automatisé (`solution.py`), un test unitaire (`test_challenge.py`) et une fiche de remédiation (`README.md`).

---

## 📋 Répartition des Défis

### 🎯 Pack Ethan (4 défis — Injections & Server-Side)

| Défi | Catégorie | Diff. | Pts | Image Docker | Flag |
| :--- | :--- | :---: | :---: | :--- | :--- |
| **SQL Injection Blind** | Web - Injection | 3/5 | 35 | `ctf/web-sqli-blind:1.0` | `CTF{bl1nd_sql1_b00l34n_3xf1ltr4t10n}` |
| **XSS Stockée (Cookie Stealing)** | Web - Client-Side | 2/5 | 25 | `ctf/web-xss-stored:1.0` | `CTF{st0r3d_xss_c00k13_h1j4ck_succ3ss}` |
| **Command Injection (PixMorph)** | Web - Injection | 2/5 | 30 | `ctf/web-cmdi-converter:1.0` | `CTF{c0mm4nd_1nj3ct10n_3x3c_sh3ll}` |
| **Path Traversal (DocViewer)** | Web - Server-Side | 1/5 | 15 | `ctf/web-lfi-traversal:1.0` | `CTF{d1r3ct0ry_tr4v3rs4l_3tc_p4sswd}` |

---

### 🎨 Pack Mathieu (3 défis — API, Tokens & Réseau Web)

| Défi | Catégorie | Diff. | Pts | Image Docker | Flag |
| :--- | :--- | :---: | :---: | :--- | :--- |
| **IDOR Profile** | Web - API & Auth | 1/5 | 20 | `ctf/web-idor-profile:1.0` | `CTF{1d0r_us3r_pr0f1l3_unpr0t3ct3d}` |
| **SSRF Metadata** | Web - Server-Side | 4/5 | 50 | `ctf/web-ssrf-metadata:1.0` | `CTF{ssrf_cl0ud_m3t4d4t4_l34k_v1}` |
| **JWT Key Confusion** | Web - Crypto | 3/5 | 40 | `ctf/web-jwt-bypass:1.0` | `CTF{jwt_k3y_c0nfus10n_rs4_h5256}` |

---

## 🛠️ Instructions pour Builder les Images Docker

Pour builder les images localement ou sur la VM 2 (Hamza) :

```bash
# 1. SQLi Blind
docker build -t ctf/web-sqli-blind:1.0 challenges/web-sqli-blind/

# 2. XSS Stored
docker build -t ctf/web-xss-stored:1.0 challenges/web-xss-stored/

# 3. Command Injection
docker build -t ctf/web-cmdi-converter:1.0 challenges/web-cmdi-converter/

# 4. Path Traversal
docker build -t ctf/web-lfi-traversal:1.0 challenges/web-lfi-traversal/
```

---

## 🧪 Tests Automatisés

Pour valider l'ensemble des défis en une seule commande :

```bash
python challenges/test_all_challenges.py
```
