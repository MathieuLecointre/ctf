import os
import subprocess
from flask import Flask, render_template, request, jsonify

app = Flask(__name__)
DEFAULT_FLAG = "CTF{local_dev_placeholder_flag}"

# En test local Windows (sans entrypoint.sh), écrit un flag factice local
if os.name == "nt":
    local_flag = os.path.join(os.path.dirname(__file__), "flag.txt")
    if not os.path.exists(local_flag):
        with open(local_flag, "w", encoding="utf-8") as f:
            f.write(os.environ.get("FLAG", DEFAULT_FLAG) + "\n")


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
    app.run(host="0.0.0.0", port=8080, debug=False)
