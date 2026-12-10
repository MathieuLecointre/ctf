# Défi Forensic — Fuite de données sur l'ENT (analyse de journaux)

| Champ | Valeur |
|---|---|
| Catégorie | Forensic |
| Difficulté | 3/5 — 150 pts |
| Image | `ctf/forensic-logs-ent:1.0` (port 8080, non-root, lecture seule) |
| Flag | Dynamique HMAC, variable d'environnement `FLAG` (jamais écrit sur le disque) |

**Énoncé (côté joueur)** : le 08/12, le pare-feu a signalé un trafic anormal vers l'ENT. Analysez le journal
d'accès du serveur web (~2000 lignes) et reconstituez les données exfiltrées.

**Contenu du journal** (généré en mémoire, propre à chaque instance) :
- trafic normal d'environ 120 étudiants du campus ;
- un attaquant extérieur : rafale de 404 (gobuster), injection SQL (sqlmap), puis exfiltration du flag
  en Base64, découpé en 6 morceaux (`?d=<morceau>&n=<numéro>`) envoyés **dans le désordre** ;
- une **fausse piste** : un étudiant charge le logo avec un paramètre `d=` qui décode en un faux flag.

**Solution** : isoler l'IP de l'attaquant (404 + sqlmap), extraire ses paramètres `d`/`n`, trier par `n`,
concaténer et décoder le Base64 (`solution.py`, ou en shell :
`grep '<IP>' access.log | grep -o 'd=[^ &]*&n=[0-9]*' | awk -F'&n=' '{print $2, $1}' | sort -n`, puis CyberChef *From Base64* avec l'alphabet « URL safe »).

**Ce que le joueur apprend** : lire un journal web, reconnaître les phases d'une attaque
(reconnaissance → exploitation → exfiltration) et repérer une exfiltration discrète.
