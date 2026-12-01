# 🛡️ CTF Orchestrator Agent (VM 2)

Micro-service FastAPI exécuté en natif sur la **VM 2 (CHALLENGES - `10.1.136.73` / `10.10.10.2`)** pour piloter le cycle de vie des conteneurs vulnérables à la demande de l'API principale (VM 1).

---

## 🚀 Fonctionnalités & Sécurité

1. **Isolation stricte gVisor (`runsc`)** :
   * Chaque conteneur de challenge est exécuté obligatoirement avec le runtime durci gVisor (`REQUIRE_GVISOR=true`, erreur HTTP `503` si absent).
   * Drop de toutes les capacités Linux (`cap_drop=['ALL']`).
   * Protection contre l'élévation de privilèges (`no-new-privileges: true`), `pids_limit=128`, `mem_limit=128m`, système de fichiers en lecture seule (`read_only=true`) + `tmpfs /tmp`.
2. **Liste blanche stricte (`challenges.yml`)** :
   * Le backend n'envoie que `id_challenge` : l'orchestrateur résout l'image depuis `challenges.yml` et vérifie qu'elle existe localement (aucun `docker pull`).
3. **Réseau par joueur & nettoyage** :
   * Chaque joueur dispose d'un bridge Docker isolé : `net_joueur{id_utilisateur}` alloué automatiquement par `default-address-pools` (`172.30.0.0/16` en `/24`).
   * Le réseau est automatiquement supprimé dès que le dernier conteneur du joueur est détruit.
4. **Expiration autonome (Contrat §3)** :
   * Label `ctf.expires_at` (UTC) à la création, nettoyage au démarrage et toutes les 60 secondes.
   * Support de `POST /instances/{id}/extend` (+30 min, plafond 3 h) et `GET /instances` pour resynchronisation.
5. **Attribution dynamique de ports & mTLS** :
   * Ports dynamiques `31001-31999` bindés sur `10.10.10.2` (protégés par `threading.Lock`).
   * Écoute mTLS stricte sur `10.10.10.2:8443` (`/opt/ctf/mtls/`).

---

## 📦 Installation & Build des images sur la VM 2

```bash
# 1. Installer l'orchestrateur
cd /opt/ctf-orchestrator
python3 -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt

# 2. Builder les images de défis (avec --network=host car la sortie conteneur est bloquée)
docker build --network=host -t ctf/web-sqli-blind:1.0 challenges/web-sqli-blind/
docker build --network=host -t ctf/web-xss-stored:1.0 challenges/web-xss-stored/
docker build --network=host -t ctf/web-cmdi-converter:1.0 challenges/web-cmdi-converter/
docker build --network=host -t ctf/web-lfi-traversal:1.0 challenges/web-lfi-traversal/
docker build --network=host -t ctf/web-idor-profile:1.0 challenges/web-idor-profile/
```

---

## 🔐 Configuration des Certificats mTLS

Les certificats générés par l'équipe réseau résident dans `/opt/ctf/mtls/` :
* `/opt/ctf/mtls/ca.crt` : Certificat de l'autorité racine commune.
* `/opt/ctf/mtls/server.crt` : Certificat serveur de la VM 2.
* `/opt/ctf/mtls/server.key` : Clé privée serveur de la VM 2.

---

## ⚙️ Déploiement en Service Systemd (Recommandé)

Créer le fichier `/etc/systemd/system/ctf-orchestrator.service` :

```ini
[Unit]
Description=CTF Orchestrator Agent (VM 2)
After=network.target docker.service wg-quick@wg0.service
Requires=docker.service wg-quick@wg0.service

[Service]
Type=simple
User=root
WorkingDirectory=/opt/ctf-orchestrator
ExecStart=/opt/ctf-orchestrator/.venv/bin/uvicorn orchestrator.main:app \
  --host 10.10.10.2 \
  --port 8443 \
  --ssl-keyfile /opt/ctf/mtls/server.key \
  --ssl-certfile /opt/ctf/mtls/server.crt \
  --ssl-ca-certs /opt/ctf/mtls/ca.crt \
  --ssl-cert-reqs 2
Restart=always
RestartSec=5

# Durcissement systemd
NoNewPrivileges=yes
ProtectSystem=strict
ProtectHome=yes
PrivateTmp=yes
ReadWritePaths=/var/run/docker.sock /opt/ctf-orchestrator

[Install]
WantedBy=multi-user.target
```

Activer et démarrer le service :
```bash
sudo systemctl daemon-reload
sudo systemctl enable --now ctf-orchestrator
sudo systemctl status ctf-orchestrator
```
