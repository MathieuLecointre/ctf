# Défi CTF : Command Injection — Image Processing Service

* **Catégorie** : Web - Injection
* **Difficulté** : Intermédiaire (3 / 5)
* **Points** : 150 pts
* **Image Docker** : `ctf/web-cmdi-converter:1.0`
* **Port interne** : `8080` (non-root)
* **Flag** : Dynamique (injecté via la variable d'environnement `FLAG` dans `/flag.txt` au démarrage)

---

## 1. Contexte du Défi
Le service en ligne `PixMorph Image Converter` permet de convertir, redimensionner et compresser des images pour le portail web.
L'application invoque des utilitaires système en arrière-plan pour exécuter les opérations de traitement.

## 2. Vulnérabilité
L'application effectue un appel système direct avec `subprocess.run(..., shell=True)` sans filtrer ni assainir les paramètres transmis par l'utilisateur (`dimensions`, `quality`) :
```python
cmd = f"echo Processing {filename} -resize {dimensions} -quality {quality}"
subprocess.run(cmd, shell=True, capture_output=True, text=True)
```

Un attaquant peut injecter des métacaractères shell (`;`, `&&`, `|`, `` ` `` ou `$()`) pour exécuter des commandes arbitraires sous l'identité du processus web (`appuser`).

## 3. Méthodologie d'Exploitation
1. Découverte de l'entrée vulnérable : champ `dimensions`.
2. Injection de commande :
   ```bash
   300x300; cat /flag.txt; echo done
   ```
3. La commande `cat /flag.txt` est exécutée et son contenu est renvoyé dans le journal de sortie du formulaire.
4. Exécution du script automatisé `solution.py` :
   ```bash
   python solution.py http://localhost:8080
   ```

## 4. Remédiation
- Ne jamais utiliser `shell=True` avec des entrées utilisateur.
- Transmettre les arguments sous forme de liste `['command', 'arg1', 'arg2']` avec `shell=False`.
- Valider strictement les formats d'entrée via des expressions régulières (ex: `^\d+x\d+$` pour les dimensions).
