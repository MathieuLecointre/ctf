import { ref } from 'vue'

/**
 * Official Database Categories (V1 + V2 OpenVPN preview)
 */
export const OFFICIAL_CATEGORIES = ['Web', 'Réseau', 'Crypto', 'Système', 'Forensic']

/**
 * Official Scoring Scale by Difficulty (1 to 5 stars)
 */
export const POINTS_BY_DIFFICULTY = {
  1: 50,
  2: 100,
  3: 150,
  4: 200,
  5: 300
}

/**
 * Mocked CTF Challenges Data - V1 Official Catalog
 * 100% Web HTTPS via Traefik Reverse Proxy
 * Docker images strictly conforming to the orchestrator whitelist (^ctf/...)
 */
export const mockChallenges = [
  {
    id: 'sqli-blind',
    title: 'SQL Injection — Blind (Booléenne & Temporelle)',
    category: 'Web',
    subcategory: 'Injection',
    categoryCode: 'WEB',
    type_acces: 'web',
    fichier_url: null,
    author: 'SecurityLab',
    points: 150,
    difficulty: 3,
    timeoutMinutes: 60,
    isActive: true,
    solvedPercent: 64,
    borderAccent: 'border-emerald-500/80',
    badgeColor: 'text-emerald-400 bg-emerald-500/10 border-emerald-500/30',
    description: `Une interface d'authentification vulnérable filtre mal les entrées utilisateur sur le paramètre "username". Les messages d'erreur détaillés de la base PostgreSQL ont été désactivés en production.

En exploitant une technique d'injection SQL aveugle (inférence booléenne ou injections temporelles avec pg_sleep()), extrayez caractère par caractère le mot de passe du compte administrateur dissimulé dans la table "secret_vault".

Format du flag attendu : CTF{...}`,
    targetSubdomain: 'sqli-blind-chal',
    targetUrl: 'https://a9f3b8c1.chal.ctf.upjv.local',
    dockerImage: 'ctf/web-sqli-blind:1.0',
    flag: 'CTF{bl1nd_sql1_b00l34n_3xf1ltr4t10n}'
  },
  {
    id: 'xss-stored',
    title: 'XSS Stockée — Bot Modérateur & Vol de Cookie',
    category: 'Web',
    subcategory: 'Client-Side',
    categoryCode: 'WEB',
    type_acces: 'web',
    fichier_url: null,
    author: 'AuditTeam',
    points: 100,
    difficulty: 2,
    timeoutMinutes: 60,
    isActive: true,
    solvedPercent: 71,
    borderAccent: 'border-blue-500/80',
    badgeColor: 'text-blue-400 bg-blue-500/10 border-blue-500/30',
    description: `Le module de commentaires de l'intranet étudiant permet de publier des avis publics. Un bot simulant le modérateur système consulte chaque nouveau message toutes les 30 secondes avec un navigateur headless.

L'absence d'assainissement HTML et l'absence de flag HttpOnly sur le cookie de session permettent d'injecter une charge JavaScript malveillante. Construisez un payload capable d'exfiltrer le cookie de session "ADMIN_TOKEN" vers votre collecteur HTTP pour usurper l'identité de l'administrateur.

Format du flag attendu : CTF{...}`,
    targetSubdomain: 'xss-stored-chal',
    targetUrl: 'https://d4e7a2b9.chal.ctf.upjv.local',
    dockerImage: 'ctf/web-xss-stored:1.0',
    flag: 'CTF{st0r3d_xss_c00k13_h1j4ck_succ3ss}'
  },
  {
    id: 'cmdi-converter',
    title: 'Command Injection — Convertisseur d\'Images',
    category: 'Web',
    subcategory: 'Injection',
    categoryCode: 'WEB',
    type_acces: 'web',
    fichier_url: null,
    author: '0xCyber',
    points: 150,
    difficulty: 3,
    timeoutMinutes: 60,
    isActive: true,
    solvedPercent: 48,
    borderAccent: 'border-emerald-500/80',
    badgeColor: 'text-emerald-400 bg-emerald-500/10 border-emerald-500/30',
    description: `L'outil de redimensionnement d'avatars utilise un appel système shell vers ImageMagick en concaténant directement le nom de fichier et le format cible fournis par l'utilisateur sans échappement.

Détournez la commande système sous-jacente via des séparateurs shell (;, &&, | ou $()) afin de lire le contenu du fichier /flag.txt sur le conteneur applicatif.

Format du flag attendu : CTF{...}`,
    targetSubdomain: 'cmdi-converter-chal',
    targetUrl: 'https://e8b2c4d9.chal.ctf.upjv.local',
    dockerImage: 'ctf/web-cmdi-converter:1.0',
    flag: 'CTF{cmd1_1m4g3_c0nv3rt3r_sh3ll_pwn}'
  },
  {
    id: 'lfi-traversal',
    title: 'Path Traversal / LFI — Inclusion de Fichiers',
    category: 'Web',
    subcategory: 'Server-Side',
    categoryCode: 'WEB',
    type_acces: 'web',
    fichier_url: null,
    author: 'SeisSiete',
    points: 150,
    difficulty: 3,
    timeoutMinutes: 60,
    isActive: true,
    solvedPercent: 51,
    borderAccent: 'border-red-500/80',
    badgeColor: 'text-red-400 bg-red-500/10 border-red-500/30',
    description: `La visionneuse de documentation interne charge dynamiquement les guides PDF et Markdown via le paramètre GET ?doc=guide.md sans validation stricte du chemin canonique.

Exploitez une traversée de répertoires (../) ou les wrappers applicatifs pour remonter l'arborescence du système de fichiers et extraire le secret stocké dans /etc/ctf/secret_flag.conf.

Format du flag attendu : CTF{...}`,
    targetSubdomain: 'lfi-traversal-chal',
    targetUrl: 'https://7a3b9c2e.chal.ctf.upjv.local',
    dockerImage: 'ctf/web-lfi-traversal:1.0',
    flag: 'CTF{lf1_p4th_tr4v3rs4l_r00t_r34d}'
  },
  {
    id: 'idor-profile',
    title: 'IDOR — API REST Étudiante Non Protégée',
    category: 'Web',
    subcategory: 'API & Auth',
    categoryCode: 'WEB',
    type_acces: 'web',
    fichier_url: null,
    author: 'Admin',
    points: 50,
    difficulty: 1,
    timeoutMinutes: 60,
    isActive: true,
    solvedPercent: 82,
    borderAccent: 'border-purple-500/80',
    badgeColor: 'text-purple-400 bg-purple-500/10 border-purple-500/30',
    description: `L'API REST du portail de scolarité expose l'endpoint :
GET /api/v1/students/{id}/dossier

Le contrôle d'accès vérifie que vous êtes connecté, mais n'associe pas le jeton de session à la ressource demandée dans l'URI. En observant les requêtes réseau et en énumérant les identifiants, inspectez le dossier de l'examinateur principal "root_examiner" pour récupérer le flag de validation.

Format du flag attendu : CTF{...}`,
    targetSubdomain: 'idor-profile-chal',
    targetUrl: 'https://c1f8e4a7.chal.ctf.upjv.local',
    dockerImage: 'ctf/web-idor-profile:1.0',
    flag: 'CTF{1d0r_unpr0t3ct3d_4p1_3ndp01nt}'
  },
  {
    id: 'ssrf-metadata',
    title: 'SSRF — Générateur PDF & Métadonnées Cloud',
    category: 'Web',
    subcategory: 'Server-Side',
    categoryCode: 'WEB',
    type_acces: 'web',
    fichier_url: null,
    author: '0xCyber',
    points: 200,
    difficulty: 4,
    timeoutMinutes: 60,
    isActive: true,
    solvedPercent: 37,
    borderAccent: 'border-red-500/80',
    badgeColor: 'text-red-400 bg-red-500/10 border-red-500/30',
    description: `Une fonctionnalité d'export PDF télécharge les ressources web soumises par les utilisateurs pour convertir des rapports HTML. Le serveur applicatif n'applique aucun filtrage sur les adresses IP privées (RFC 1918) ni sur les schémas d'URL internes.

Exploitez cette faille SSRF pour interroger le service de métadonnées interne du cluster (169.254.169.254) ainsi que l'API d'administration interne non exposée publiquement.

Format du flag attendu : CTF{...}`,
    targetSubdomain: 'ssrf-metadata-chal',
    targetUrl: 'https://b7e3f1a2.chal.ctf.upjv.local',
    dockerImage: 'ctf/web-ssrf-metadata:1.0',
    flag: 'CTF{ssrf_cl0ud_m3t4d4t4_3xf1ltr4t10n}'
  },
  {
    id: 'jwt-bypass',
    title: 'JWT Algorithm Confusion (RS256 → HS256)',
    category: 'Web',
    subcategory: 'API & Auth',
    categoryCode: 'WEB',
    type_acces: 'web',
    fichier_url: null,
    author: 'SecurityLab',
    points: 300,
    difficulty: 5,
    timeoutMinutes: 60,
    isActive: true,
    solvedPercent: 24,
    borderAccent: 'border-purple-500/80',
    badgeColor: 'text-purple-400 bg-purple-500/10 border-purple-500/30',
    description: `L'application confie les habilitations administratives à un jeton JWT signé asymétriquement (RS256), dont la clé publique est exposée sur /.well-known/jwks.json.

Le parseur JWT accepte une rétrogradation d'algorithme vers HS256 et utilise alors la clé publique RSA comme secret HMAC partagé. Forgez un jeton avec {"role": "administrator"} signé en HS256 à l'aide de la clé publique pour accéder à /admin/secret.

Format du flag attendu : CTF{...}`,
    targetSubdomain: 'jwt-bypass-chal',
    targetUrl: 'https://f2d9c1b8.chal.ctf.upjv.local',
    dockerImage: 'ctf/web-jwt-bypass:1.0',
    flag: 'CTF{jwt_rs256_t0_hs256_k3y_c0nfus10n}'
  },
  {
    id: 'crypto-rsa-weak',
    title: 'RSA Weak Keys — Factorisation de Module',
    category: 'Crypto',
    subcategory: 'Asymétrique',
    categoryCode: 'CRYP',
    type_acces: 'fichier',
    fichier_url: '/downloads/rsa_weak_keys.zip',
    author: '0xDEADBEEF',
    points: 100,
    difficulty: 2,
    timeoutMinutes: 60,
    isActive: true,
    solvedPercent: 59,
    borderAccent: 'border-amber-500/80',
    badgeColor: 'text-amber-400 bg-amber-500/10 border-amber-500/30',
    description: `Un message confidentiel a été chiffré avec une clé publique RSA générée à la hâte. L'archive contient la clé publique (public.pem) et le chiffré (cipher.bin).

Analysez la taille ou les propriétés mathématiques du module N, retrouvez les facteurs premiers p et q, reconstruisez la clé privée et déchiffrez le secret.

Format du flag attendu : CTF{...}`,
    targetSubdomain: null,
    targetUrl: null,
    dockerImage: null,
    flag: 'CTF{rs4_sm4ll_pr1m3s_f4ct0r1z3d}'
  },
  {
    id: 'forensic-pcap-exfil',
    title: 'Analyse PCAP — Exfiltration DNS Suspecte',
    category: 'Forensic',
    subcategory: 'Réseau / PCAP',
    categoryCode: 'FOR',
    type_acces: 'fichier',
    fichier_url: '/downloads/capture_suspecte.pcap',
    author: 'AuditTeam',
    points: 100,
    difficulty: 2,
    timeoutMinutes: 60,
    isActive: true,
    solvedPercent: 53,
    borderAccent: 'border-cyan-500/80',
    badgeColor: 'text-cyan-400 bg-cyan-500/10 border-cyan-500/30',
    description: `Une sonde réseau a capturé un trafic inhabituel sortant d'un poste de travail compromis. Téléchargez la capture Wireshark (.pcap) et inspectez les requêtes DNS.

Reconstituez les sous-domaines encodés en hexadécimal ou Base32 pour retrouver le flag exfiltré par l'attaquant.

Format du flag attendu : CTF{...}`,
    targetSubdomain: null,
    targetUrl: null,
    dockerImage: null,
    flag: 'CTF{dns_tunn3l1ng_pc4p_d3c0d3d}'
  }
]

/**
 * Shared reactive catalog state for offline resilience across Player & Admin views
 */
export const sharedChallenges = ref([...mockChallenges])

export default mockChallenges
