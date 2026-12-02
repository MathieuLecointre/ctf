# LinkPreview — Défi Web SSRF & Métadonnées (`ctf/web-ssrf-metadata:1.0`)

Application pédagogique FastAPI (« LinkPreview ») illustrant les limites d'un filtrage d'URL naïf basé sur des chaînes de caractères par rapport à la normalisation d'adresses IPv4.

## Objectif

L'application propose un aperçu d'URL côté serveur (`POST /api/preview`) et s'exécute dans un environnement cloud simulé disposant d'un service interne de métadonnées en mémoire. Le filtre initial bloque les adresses littérales les plus évidentes, mais la couche de résolution accepte les représentations alternatives d'adresses IPv4 et le DNS interne simulé, permettant d'accéder aux informations de rôle IAM contenant la variable `FLAG`.

## Build & Exécution (VM 2 — gVisor)

```bash
# Construction de l'image
docker build -t ctf/web-ssrf-metadata:1.0 challenges/web-ssrf-metadata

# Lancement durci avec injection du FLAG au runtime
docker run --rm -d -p 8080:8080 \
  -e FLAG='CTF{test_hmac_flag}' \
  --cap-drop=ALL --read-only --tmpfs /tmp:size=16m --memory=128m --pids-limit=128 \
  --name ssrf-test ctf/web-ssrf-metadata:1.0
```

## Vérification rapide

* `GET /health` → `200 OK` (`{"status": "ok"}`)
* `POST /api/preview` avec schéma non-HTTP (`file://`) ou adresse littérale bloquée → `400`
* `POST /api/preview` avec une représentation normalisée ou `metadata.internal` → `200` (arborescence `/latest/meta-data/`)
* `POST /api/preview` avec un hôte externe → `502` (sans sortie réseau)
