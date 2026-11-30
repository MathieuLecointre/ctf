import os
from flask import Flask, render_template, request, jsonify, send_file, Response

app = Flask(__name__)
DEFAULT_FLAG = "CTF{d1r3ct0ry_tr4v3rs4l_3tc_p4sswd}"
FLAG = os.environ.get("FLAG", DEFAULT_FLAG)

BASE_DIR = os.path.dirname(os.path.abspath(__file__))
DOCS_DIR = os.path.join(BASE_DIR, "documents")
os.makedirs(DOCS_DIR, exist_ok=True)

# Création des documents légitimes
docs = {
    "guide_s5.txt": "Bienvenue en Semestre 5 BUT Informatique.\nParcours RACA (Développement) et RACD (Données).\nConsultez vos plannings sur l'ENT.",
    "reglement_interieur.txt": "Règlement des études et des examens - Université de Picardie Jules Verne.\nArticle 1 : La présence aux TD/TP est obligatoire.\nArticle 2 : Tout plagiat ou fraude entraîne la saisine du conseil de discipline.",
    "contact_scolarite.txt": "Secrétariat Pédagogique UPJV :\nEmail : scolarite-info@u-picardie.fr\nTéléphone : 03 22 82 72 00\nBâtiment Sciences & Technologies."
}

for name, text in docs.items():
    path = os.path.join(DOCS_DIR, name)
    if not os.path.exists(path):
        with open(path, "w", encoding="utf-8") as f:
            f.write(text)

# Création d'un faux etc/passwd et flag.txt localement pour les tests
LOCAL_ETC = os.path.join(BASE_DIR, "fake_system", "etc")
os.makedirs(LOCAL_ETC, exist_ok=True)
fake_passwd = f"""root:x:0:0:root:/root:/bin/bash
daemon:x:1:1:daemon:/usr/sbin:/usr/sbin/nologin
bin:x:2:2:bin:/bin:/usr/sbin/nologin
sys:x:3:3:sys:/dev:/usr/sbin/nologin
ctf_admin:x:1001:1001:{FLAG}:/home/ctf_admin:/bin/bash
student:x:1002:1002:Student User:/home/student:/bin/bash
"""
with open(os.path.join(LOCAL_ETC, "passwd"), "w", encoding="utf-8") as f:
    f.write(fake_passwd)

with open(os.path.join(BASE_DIR, "flag.txt"), "w", encoding="utf-8") as f:
    f.write(FLAG + "\n")

# Si possible (environnements Linux / Docker), écrit aussi /flag.txt
try:
    with open("/flag.txt", "w", encoding="utf-8") as f:
        f.write(FLAG + "\n")
except Exception:
    pass

@app.route("/")
def index():
    return render_template("index.html")

@app.route("/health")
def health():
    return jsonify({"status": "healthy", "service": "UPJV DocViewer"})

@app.route("/api/documents", methods=["GET"])
def list_documents():
    files = [f for f in os.listdir(DOCS_DIR) if f.endswith(".txt")]
    return jsonify({"documents": files})

@app.route("/api/view", methods=["GET"])
def view_document():
    """
    Point de terminaison vulnérable à une traversée de répertoire (Path Traversal / LFI).
    Le paramètre 'file' est concaténé avec os.path.join sans vérification d'échappement.
    """
    filename = request.args.get("file", "guide_s5.txt")

    if not filename:
        return jsonify({"error": "Paramètre file requis."}), 400

    # VULNÉRABILITÉ INTENTIONNELLE :
    # os.path.join autorise les séquences "../" sans validation de canonical path
    target_path = os.path.join(DOCS_DIR, filename)

    # Fallback pour environnement de test local Windows
    if not os.path.exists(target_path) and "etc/passwd" in filename.replace("\\", "/"):
        target_path = os.path.join(LOCAL_ETC, "passwd")

    try:
        if not os.path.exists(target_path):
            return jsonify({
                "error": "Fichier introuvable.",
                "path_attempted": target_path
            }), 404

        with open(target_path, "r", encoding="utf-8", errors="ignore") as f:
            content = f.read()

        return jsonify({
            "success": True,
            "filename": filename,
            "content": content
        })
    except Exception as e:
        return jsonify({"error": f"Erreur de lecture : {str(e)}"}), 500

if __name__ == "__main__":
    app.run(host="0.0.0.0", port=80, debug=False)
