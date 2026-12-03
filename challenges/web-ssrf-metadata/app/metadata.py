import json
import os
import threading
from http.server import BaseHTTPRequestHandler, HTTPServer
from typing import Optional, Tuple

# Flag lu dynamiquement au démarrage du conteneur (aucune valeur figée au build)
FLAG = os.getenv("FLAG", "CTF{dev_flag_placeholder}")


def _build_metadata_tree() -> dict:
    """Construit l'arborescence IMDS v1 en mémoire."""
    iam_credentials = {
        "Code": "Success",
        "LastUpdated": "2026-12-01T10:00:00Z",
        "Type": "AWS-HMAC",
        "AccessKeyId": "ASIAQ7LINKPREVIEWPROD",
        "SecretAccessKey": FLAG,
        "Token": "IQoJb3JpZ2luX2VjEJ///////////wEaCWV1LXdlc3QtMyJHMEUCIQDL1nkPr3v1ew",
        "Expiration": "2026-12-31T23:59:59Z",
        "Note": f"LinkPreview Production IAM Role - {FLAG}",
    }

    return {
        "/": ("text/plain", "latest/"),
        "/latest": ("text/plain", "meta-data/"),
        "/latest/": ("text/plain", "meta-data/"),
        "/latest/meta-data": ("text/plain", "hostname\ninstance-id\nlocal-ipv4\niam/"),
        "/latest/meta-data/": ("text/plain", "hostname\ninstance-id\nlocal-ipv4\niam/"),
        "/latest/meta-data/hostname": (
            "text/plain",
            "linkpreview-prod-eu-west-3.compute.internal",
        ),
        "/latest/meta-data/instance-id": ("text/plain", "i-0a9f3b8c1d4e7a2b9"),
        "/latest/meta-data/local-ipv4": ("text/plain", "10.42.0.17"),
        "/latest/meta-data/iam": ("text/plain", "security-credentials/"),
        "/latest/meta-data/iam/": ("text/plain", "security-credentials/"),
        "/latest/meta-data/iam/security-credentials": (
            "text/plain",
            "linkpreview-prod-role",
        ),
        "/latest/meta-data/iam/security-credentials/": (
            "text/plain",
            "linkpreview-prod-role",
        ),
        "/latest/meta-data/iam/security-credentials/linkpreview-prod-role": (
            "application/json",
            json.dumps(iam_credentials, indent=2),
        ),
    }


_METADATA_TREE = _build_metadata_tree()


def query_metadata(path: str) -> Tuple[int, str, str]:
    """
    Résout une requête vers le service de métadonnées simulé en mémoire.
    Retourne (status_code, content_type, body).
    """
    clean_path = "/" + path.lstrip("/") if path else "/"
    entry = _METADATA_TREE.get(clean_path)
    if entry is None:
        return (
            404,
            "text/plain",
            "404 - Not Found",
        )
    content_type, body = entry
    return 200, content_type, body


class _InternalMetadataHandler(BaseHTTPRequestHandler):
    """Handler HTTP interne minimaliste lié uniquement à 127.0.0.1:9169."""

    def do_GET(self):
        status_code, content_type, body = query_metadata(self.path.split("?", 1)[0])
        encoded = body.encode("utf-8")
        self.send_response(status_code)
        self.send_header("Content-Type", content_type)
        self.send_header("Content-Length", str(len(encoded)))
        self.end_headers()
        self.wfile.write(encoded)

    def log_message(self, format, *args):
        return


_server_started = False


def start_internal_metadata_server() -> Optional[threading.Thread]:
    """
    Démarre le service de métadonnées interne sur 127.0.0.1:9169 en thread daemon.
    Jamais exposé sur 0.0.0.0 ni sur 8080.
    """
    global _server_started
    if _server_started:
        return None
    _server_started = True
    try:
        httpd = HTTPServer(("127.0.0.1", 9169), _InternalMetadataHandler)
        thread = threading.Thread(target=httpd.serve_forever, daemon=True)
        thread.start()
        return thread
    except OSError:
        return None

