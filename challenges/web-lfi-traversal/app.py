import os
from flask import Flask, render_template, request, jsonify

app = Flask(__name__)
DEFAULT_FLAG = "CTF{local_dev_placeholder_flag}"

BASE_DIR = os.path.dirname(os.path.abspath(__file__))
DOCS_DIR = os.path.join(BASE_DIR, "documents")
LOCAL_ETC = os.path.join(BASE_DIR, "fake_system", "etc")

# En test local Windows uniquement (sans Docker /tmp/flag.txt), écrit un flag factice local
if os.name == "nt":
    os.makedirs(DOCS_DIR, exist_ok=True)
    local_flag = os.path.join(BASE_DIR, "flag.txt")
    if not os.path.exists(local_flag):
        with open(local_flag, "w", encoding="utf-8") as f:
            f.write(os.environ.get("FLAG", DEFAULT_FLAG) + "\n")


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
    app.run(host="0.0.0.0", port=8080, debug=False)
