import os
import subprocess
from flask import Flask, render_template, request, jsonify

app = Flask(__name__)
DEFAULT_FLAG = "CTF{c0mm4nd_1nj3ct10n_3x3c_sh3ll}"
FLAG = os.environ.get("FLAG", DEFAULT_FLAG)

# Création du fichier /flag.txt pour l'environnement du conteneur
FLAG_PATH = "/flag.txt"
try:
    with open(FLAG_PATH, "w") as f:
        f.write(FLAG + "\n")
except Exception:
    # Si exécuté localement sans droits root sur C:\
    local_flag = os.path.join(os.path.dirname(__file__), "flag.txt")
    with open(local_flag, "w") as f:
        f.write(FLAG + "\n")

UPLOAD_DIR = os.path.join(os.path.dirname(__file__), "uploads")
os.makedirs(UPLOAD_DIR, exist_ok=True)

# Crée une image exemple si vide
sample_file = os.path.join(UPLOAD_DIR, "avatar.png")
if not os.path.exists(sample_file):
    with open(sample_file, "wb") as f:
        f.write(b"\x89PNG\r\n\x1a\n\x00\x00\x00\rIHDR\x00\x00\x00\x01\x00\x00\x00\x01\x08\x06\x00\x00\x00\x1f\x15c4\x00\x00\x00\nIDATx\x9cc\x00\x01\x00\x00\x05\x00\x01\r\n-\xb4\x00\x00\x00\x00IEND\xaeB`\x82")

@app.route("/")
def index():
    return render_template("index.html")

@app.route("/health")
def health():
    return jsonify({"status": "healthy", "service": "PixMorph Converter"})

@app.route("/api/convert", methods=["POST"])
def convert():
    """
    Point de terminaison vulnérable à une injection de commande shell (OS Command Injection).
    Le paramètre 'dimensions' ou 'quality' est directement interpolé dans un appel système shell=True.
    """
    data = request.get_json(silent=True) or request.form
    filename = data.get("filename", "avatar.png")
    dimensions = data.get("dimensions", "150x150")
    quality = data.get("quality", "85")

    # VULNÉRABILITÉ INTENTIONNELLE :
    # La commande système est exécutée avec shell=True sans guillemets ni assainissement des arguments.
    # Un attaquant peut injecter : 150x150; cat /flag.txt
    cmd = f"echo Processing {filename} -resize {dimensions} -quality {quality}"

    # Exécution de la commande système
    try:
        proc = subprocess.run(
            cmd,
            shell=True,
            capture_output=True,
            text=True,
            timeout=5
        )
        output = proc.stdout + proc.stderr
        return jsonify({
            "success": proc.returncode == 0,
            "command_executed": cmd,
            "output": output.strip()
        })
    except subprocess.TimeoutExpired:
        return jsonify({"success": False, "error": "Délai d'exécution dépassé."}), 504
    except Exception as e:
        return jsonify({"success": False, "error": str(e)}), 500

if __name__ == "__main__":
    app.run(host="0.0.0.0", port=80, debug=False)
