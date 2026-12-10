# Défi Crypto — Messagerie chiffrée de l'ENT (clé XOR réutilisée)

| Champ | Valeur |
|---|---|
| Catégorie | Crypto |
| Difficulté | 2/5 — 100 pts |
| Image | `ctf/crypto-xor-messagerie:1.0` (port 8080, non-root, lecture seule) |
| Flag | Dynamique HMAC, variable d'environnement `FLAG` (jamais écrit sur le disque) |

**Énoncé (côté joueur)** : la messagerie « sécurisée » de l'ENT protège les messages avec un chiffrement maison.
Un message confidentiel du doyen a été intercepté. Lisez-le.

**Vulnérabilité** : chiffrement XOR avec une clé courte, répétée et réutilisée pour tous les messages
(« two-time pad »). Le service permet de chiffrer un texte choisi : `clé = chiffré XOR clair`.

**Solution** : faire chiffrer `"A" * longueur`, puis `clair_doyen = chiffré_doyen XOR chiffré_A XOR "A"…`
(`solution.py`, ou CyberChef : *From Hex* → *XOR*).

**Ce que le joueur apprend** : XOR n'est pas un chiffrement sûr si la clé est réutilisée ;
il faut un algorithme éprouvé (AES-GCM, ChaCha20-Poly1305) avec un nonce unique par message.
