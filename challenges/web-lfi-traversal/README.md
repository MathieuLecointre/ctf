# Défi CTF : Path Traversal & Arbitrary File Read

* **Catégorie** : Web - Server-Side
* **Difficulté** : Intermédiaire (3 / 5)
* **Points** : 150 pts
* **Image Docker** : `ctf/web-lfi-traversal:1.0`
* **Port interne** : `8080` (non-root)
* **Flag** : Dynamique (injecté via la variable d'environnement `FLAG` dans `/flag.txt` au démarrage)

---

## 1. Contexte du Défi
Le portail `UPJV DocViewer` offre un catalogue de documents téléchargeables et consultables en ligne (règlement intérieur, guides pédagogiques...).
L'utilisateur transmet le nom du fichier à visualiser via le paramètre GET `file`.

## 2. Vulnérabilité
L'application résout le chemin du fichier demandé en utilisant `os.path.join` sans vérifier si le chemin canonique résultant reste confiné au répertoire `documents/` :
```python
target_path = os.path.join(DOCS_DIR, filename)
with open(target_path, "r") as f:
    content = f.read()
```

Un attaquant peut injecter des séquences de remontée d'arborescence (`../`) pour lire des fichiers système (`/etc/passwd`) ou sensibles (`/flag.txt`, `/tmp/flag.txt`).

## 3. Méthodologie d'Exploitation
1. Découverte du paramètre vulnérable : `/api/view?file=guide_s5.txt`.
2. Injection de la séquence de traversée pour lire `/flag.txt` :
   ```
   /api/view?file=../../../../flag.txt
   ```
3. Exécution du script automatisé `solution.py` :
   ```bash
   python solution.py http://localhost:8080
   ```

## 4. Remédiation
- Valider le nom de fichier avec une liste blanche ou `os.path.basename(filename)`.
- Vérifier que le chemin canonique absolu appartient bien au répertoire autorisé :
  ```python
  safe_path = os.path.abspath(os.path.join(DOCS_DIR, filename))
  if not safe_path.startswith(os.path.abspath(DOCS_DIR)):
      return jsonify({"error": "Accès interdit."}), 403
  ```
