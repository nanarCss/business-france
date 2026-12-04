# -*- coding: utf-8 -*-
import os
import json
import time
import re
try:
    from google import genai
except ImportError:
    genai = None

GEMINI_API_KEY = os.getenv('GEMINI_API_KEY')

DEFAULT_MODELS = (
    'gemini-4-hydrogen',
    'gemini-3.5-flash-lite',
    'gemini-3.8-flash',
    'gemini-3.6-flash',
)

# Modèles dont le thinking par défaut est >= medium (réduit à low pour le tri JSON)
LOW_THINKING_MODELS = frozenset({
    'gemini-4-hydrogen',
    'gemini-4-neon',
    'gemini-4-carbon',
    'gemini-3.8-flash',
    'gemini-3.6-flash',
})

SCORING_RESPONSE_FORMAT = {
    'type': 'text',
    'mime_type': 'application/json',
    'schema': {
        'type': 'object',
        'properties': {
            'resultats': {
                'type': 'array',
                'items': {
                    'type': 'object',
                    'properties': {
                        'id': {'type': 'integer'},
                        'score': {'type': 'integer'},
                        'raison': {'type': 'string'},
                    },
                    'required': ['id', 'score', 'raison'],
                },
            }
        },
        'required': ['resultats'],
    },
}

PROFIL_CANDIDAT = """
Je suis un ingénieur systèmes Linux / DevOps / Cloud / SRE avec une forte appétence pour la Data.

COMPÉTENCES PRINCIPALES :
- Systèmes Linux : administration, hardening, troubleshooting, scripting, gestion de parcs serveurs
- DevOps & SRE : CI/CD (GitLab CI, GitHub Actions, Jenkins), Infrastructure as Code (Terraform, Ansible, Pulumi)
- Containers & Orchestration : Docker, Kubernetes (notions), Helm
- Cloud : AWS, GCP, Azure (notions et pratique)
- Monitoring & Observabilité : Prometheus, Grafana, Datadog, ELK Stack, Nagios, Zabbix
- Scripting & Automation : Python, Bash, Go
- Réseau : TCP/IP, DNS, DHCP, firewalls, VPN, reverse proxy (Nginx, HAProxy)
- Data Engineering : pipelines de données, ETL, SQL, Kafka, Spark (niveau intermédiaire)

POSTES RECHERCHÉS (par ordre de préférence) :
1. Administrateur Systèmes Linux / Ingénieur Systèmes
2. DevOps Engineer / SRE / Platform Engineer
3. Cloud Engineer / Infrastructure Engineer
4. Ingénieur Infrastructure / Infra & Ops
5. Data Engineer avec composante DevOps/Cloud
6. MLOps Engineer
7. IT Finance / DevOps dans la finance de marché

CE QUE J'AIME :
- Missions avec de la responsabilité technique
- Environnements Linux (Debian, Ubuntu, RHEL, CentOS...)
- Automatisation et amélioration continue
- Administration et exploitation d'infrastructure
- Environnements Cloud ou hybrides
- Grandes entreprises ou scale-ups avec de vraies infras
- Bonne rémunération VIE et grandes villes en Asie

CE QUE JE N'AIME PAS :
- Support utilisateur / helpdesk / N1-N2
- Postes purement fonctionnels ou commerciaux
- Postes 100% Windows sans composante Linux
- Missions sans aucune composante technique
"""

def _extract_scores_json(text_resp):
    """Extrait et normalise la liste de scores depuis la réponse texte du modèle."""
    cleaned = (text_resp or '').strip()
    if not cleaned:
        raise ValueError("Réponse Gemini vide")

    if cleaned.startswith('```json'):
        cleaned = cleaned[7:]
    elif cleaned.startswith('```'):
        cleaned = cleaned[3:]
    if cleaned.endswith('```'):
        cleaned = cleaned[:-3]
    cleaned = cleaned.strip()

    try:
        parsed = json.loads(cleaned)
    except json.JSONDecodeError:
        indices = [i for i in (cleaned.find('{'), cleaned.find('[')) if i != -1]
        if not indices:
            raise
        parsed, _ = json.JSONDecoder().raw_decode(cleaned, min(indices))

    if isinstance(parsed, dict):
        items = parsed.get('resultats')
        if not isinstance(items, list):
            raise ValueError("Clé 'resultats' manquante dans la réponse JSON")
    elif isinstance(parsed, list):
        items = parsed
    else:
        raise ValueError(f"Format JSON inattendu: {type(parsed).__name__}")

    scores_map = {}
    for r in items:
        if not isinstance(r, dict) or 'id' not in r or 'score' not in r:
            continue
        offre_id = int(r['id'])
        score = max(0, min(100, int(round(float(r['score'])))))
        scores_map[offre_id] = {
            'score': score,
            'raison': str(r.get('raison', '') or ''),
        }
    if not scores_map:
        raise ValueError("Aucun score exploitable retourné par le modèle")
    return scores_map


def _is_transient_quota_error(error):
    """Indique si l'erreur correspond à une limite temporaire (RPM/TPM) justifiant une attente."""
    error_msg = str(error)
    lower = error_msg.lower()
    is_quota = (
        getattr(error, 'status_code', None) == 429
        or '429' in error_msg
        or 'resource_exhausted' in lower
        or 'quota' in lower
    )
    if not is_quota:
        return False
    return (
        'limit: 0' not in error_msg
        and 'perday' not in lower
        and 'per_day' not in lower
        and 'daily' not in lower
    )


def trier_offres_ia(offres):
    """Trie les offres par pertinence via Gemini et attribue un score 0-100"""
    if not offres:
        return []

    api_key = os.getenv('GEMINI_API_KEY') or GEMINI_API_KEY
    if not api_key:
        print("⚠️ Pas de clé API Gemini, pas de tri sémantique.")
        return offres
    if genai is None:
        print("⚠️ SDK google-genai non installé, pas de tri sémantique.")
        return offres

    print(f"🤖 Analyse IA de {len(offres)} offre(s)...")

    try:
        # Modèle principal puis modèles de secours GA (Free Tier) sur l'API v1
        model_candidates = [m for m in [os.getenv('GEMINI_MODEL'), *DEFAULT_MODELS] if m]
        model_candidates = list(dict.fromkeys(model_candidates))
        client = genai.Client(api_key=api_key)

        # Préparer le prompt
        offres_text = ""
        for i, o in enumerate(offres):
            offres_text += f"ID {i}:\n"
            offres_text += f"Titre: {o.get('titre', '')}\n"
            offres_text += f"Entreprise: {o.get('entreprise', '')}\n"
            offres_text += f"Lieu: {o.get('lieu', '')}\n"
            offres_text += f"Mission: {(o.get('mission') or '')[:400]}\n\n"

        prompt = f"""
        Voici une liste d'offres d'emploi VIE et mon profil.

        MON PROFIL:
        {PROFIL_CANDIDAT}

        TACHE:
        Pour chaque offre, attribue un score de pertinence de 0 à 100 :
        - 90-100 : parfaitement aligné (DevOps/SRE/Cloud en Asie, grande entreprise)
        - 70-89  : très pertinent (bon match technique même si pas 100% DevOps)
        - 50-69  : intéressant (Data Engineer, IT Finance avec infra cloud)
        - 30-49  : peu pertinent (trop fonctionnel, mauvais match technique)
        - 0-29   : hors sujet (support, commercial, pas tech)

        Retourne UNIQUEMENT un objet JSON avec la clé "resultats" contenant une liste d'objets :
        {{"resultats": [{{"id": 0, "score": 85, "raison": "SRE Kubernetes chez Société Générale, parfait match"}}]}}
        Chaque "raison" doit faire au maximum 15 mots.

        LISTE DES OFFRES:
        {offres_text}
        """

        def _call(name):
            if hasattr(client, 'interactions'):
                kwargs = {
                    'model': name,
                    'input': prompt,
                    'store': False,
                    'response_format': SCORING_RESPONSE_FORMAT,
                }
                if name in LOW_THINKING_MODELS:
                    kwargs['generation_config'] = {'thinking_level': 'low'}
                interaction = client.interactions.create(**kwargs)
                if getattr(interaction, 'status', None) == 'failed':
                    raise RuntimeError(
                        f"Interaction en échec pour {name}: {getattr(interaction, 'errors', None)}"
                    )
                return interaction.output_text
            response = client.models.generate_content(model=name, contents=prompt)
            return response.text

        max_retries = 2
        scores_map = None
        last_error = None
        for name in model_candidates:
            for attempt in range(max_retries):
                try:
                    print(f"🤖 Modèle : {name}")
                    text_resp = _call(name)
                    scores_map = _extract_scores_json(text_resp)
                    break
                except Exception as e:
                    last_error = e
                    error_msg = str(e)
                    print(f"⚠️ Erreur Gemini ({name}) : {error_msg[:300]}")
                    if _is_transient_quota_error(e) and attempt < max_retries - 1:
                        match = re.search(
                            r"(?:seconds:\s*|retry(?:\s+after|\s+in)?\s*)(\d+)",
                            error_msg,
                            re.IGNORECASE,
                        )
                        wait = int(match.group(1)) + 2 if match else 60
                        if wait > 120:
                            break
                        print(f"⏳ Attente de {wait}s avant réessai ({attempt + 1}/{max_retries})...")
                        time.sleep(wait)
                    else:
                        break  # modèle indisponible -> modèle suivant
            if scores_map is not None:
                break

        if scores_map is None:
            raise last_error or RuntimeError("Aucun modèle Gemini disponible")

        # Attribuer les scores aux offres
        for i, offre in enumerate(offres):
            if i in scores_map:
                offre['score_ia'] = scores_map[i]['score']
                offre['raison_ia'] = scores_map[i]['raison']
            else:
                offre['score_ia'] = 0
                offre['raison_ia'] = ''

        # Trier par score décroissant
        offres_triees = sorted(offres, key=lambda x: x.get('score_ia', 0), reverse=True)

        # Log les top offres
        for o in offres_triees[:5]:
            print(f"  🏆 {o['score_ia']}/100 — {o['titre'][:45]} | {o.get('raison_ia', '')}")

        print(f"✅ Tri IA effectué ({len(offres_triees)} offres scorées)")
        return offres_triees

    except Exception as e:
        print(f"❌ Erreur Gemini: {e}")
        return offres # Fallback ordre original
