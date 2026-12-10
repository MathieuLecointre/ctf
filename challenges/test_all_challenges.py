"""
Test global automatisé pour le pack des 4 défis CTF (Ethan - Injections & Server).
Vérifie que les 4 défis démarrent et que les vulnérabilités et flags sont 100% fonctionnels.
"""
import subprocess
import sys
import os

CHALLENGES = [
    ("web-sqli-blind", "test_challenge.py"),
    ("web-xss-stored", "test_challenge.py"),
    ("web-cmdi-converter", "test_challenge.py"),
    ("web-lfi-traversal", "test_challenge.py"),
    ("crypto-xor-messagerie", "test_challenge.py"),
    ("forensic-logs-ent", "test_challenge.py")
]

def run_all():
    base_dir = os.path.dirname(os.path.abspath(__file__))
    all_passed = True

    print("=" * 60)
    print("🚀 VALIDATION DU PACK DE DÉFIS CTF (ETHAN - 4 DÉFIS)")
    print("=" * 60)

    for chal_dir, test_file in CHALLENGES:
        script_path = os.path.join(base_dir, chal_dir, test_file)
        print(f"\n[+] Exécution du test unitaire : {chal_dir}/{test_file} ...")
        proc = subprocess.run([sys.executable, script_path], capture_output=True, text=True)
        
        if proc.returncode == 0:
            print(f"  ✅ {chal_dir} : SUCCÈS")
            for line in proc.stdout.strip().split("\n"):
                if "SUCCESS" in line:
                    print(f"     {line}")
        else:
            print(f"  ❌ {chal_dir} : ÉCHEC")
            print(proc.stdout)
            print(proc.stderr)
            all_passed = False

    print("\n" + "=" * 60)
    if all_passed:
        print("🏆 TOUS LES DÉFIS SONT VALIDÉS ET FONCTIONNELS À 100% !")
    else:
        print("⚠️ CERTAINS TESTS ONT ÉCHOUÉ.")
    print("=" * 60)

    return all_passed

if __name__ == "__main__":
    success = run_all()
    sys.exit(0 if success else 1)
