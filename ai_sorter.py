# -*- coding: utf-8 -*-
import os
import json
import time
import re
import warnings

# Prise en charge du SDK moderne google-genai avec rétrocompatibilité google-generativeai
try:
    from google import genai
    USE_GENAI_SDK = True
except ImportError:
    with warnings.catch_warnings():
        warnings.filterwarnings("ignore", category=FutureWarning)
        import google.generativeai as genai
    USE_GENAI_SDK = False

GEMINI_API_KEY = os.getenv('GEMINI_API_KEY')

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

def trier_offres_ia(offres):
    """Trie les offres par pertinence via Gemini et attribue un score 0-100"""
    if not offres:
        return []
    
    if not GEMINI_API_KEY:
        print("⚠️ Pas de clé API Gemini, pas de tri sémantique.")
        return offres

    print(f"🤖 Analyse IA de {len(offres)} offre(s)...")
    
    try:
        # Modèle principal puis modèles de secours si indisponible / sans quota
        model_candidates = [m for m in [
            os.getenv('GEMINI_MODEL'),
            'gemini-3-flash-preview',
            'gemini-2.5-flash',
            'gemini-2.5-flash-lite',
        ] if m]
        model_candidates = list(dict.fromkeys(model_candidates))
        if USE_GENAI_SDK:
            client = genai.Client(api_key=GEMINI_API_KEY)
        else:
            genai.configure(api_key=GEMINI_API_KEY)
        
        # Préparer le prompt
        offres_text = ""
        for i, o in enumerate(offres):
            offres_text += f"ID {i}:\n"
            offres_text += f"Titre: {o['titre']}\n"
            offres_text += f"Entreprise: {o['entreprise']}\n"
            offres_text += f"Lieu: {o['lieu']}\n"
            offres_text += f"Mission: {o['mission'][:400]}\n\n"
            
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
        
        Retourne UNIQUEMENT un tableau JSON d'objets avec "id" (int), "score" (int 0-100), "raison" (string courte max 15 mots).
        Exemple: [{{"id": 0, "score": 85, "raison": "SRE Kubernetes chez Société Générale, parfait match"}}, ...]
        
        IMPORTANT: Ne mets PAS de markdown autour. Juste le JSON brut.
        
        LISTE DES OFFRES:
        {offres_text}
        """
        
        def _call(name):
            if USE_GENAI_SDK:
                return client.models.generate_content(model=name, contents=prompt)
            return genai.GenerativeModel(name).generate_content(prompt)

        max_retries = 3
        response = None
        last_error = None
        for name in model_candidates:
            for attempt in range(max_retries):
                try:
                    print(f"🤖 Modèle : {name}")
                    response = _call(name)
                    break
                except Exception as e:
                    last_error = e
                    error_msg = str(e)
                    print(f"⚠️ Erreur Gemini ({name}) : {error_msg[:300]}")
                    is_quota = "429" in error_msg or "quota" in error_msg.lower()
                    # Quota temporaire (limite/minute) : on attend et on réessaie
                    if is_quota and "limit: 0" not in error_msg and attempt < max_retries - 1:
                        match = re.search(r"(?:seconds:\s*|retry in\s*)(\d+)", error_msg)
                        wait = int(match.group(1)) + 2 if match else 60
                        print(f"⏳ Attente de {wait}s avant réessai ({attempt + 1}/{max_retries})...")
                        time.sleep(wait)
                    else:
                        break  # modèle indisponible -> modèle suivant
            if response is not None:
                break

        if response is None:
            raise last_error or RuntimeError("Aucun modèle Gemini disponible")
                    
        text_resp = response.text.strip()
        
        # Nettoyage si l'IA met du markdown
        if text_resp.startswith('```json'): text_resp = text_resp[7:]
        if text_resp.startswith('```'): text_resp = text_resp[3:]
        if text_resp.endswith('```'): text_resp = text_resp[:-3]
        text_resp = text_resp.strip()
        # Extraire le tableau JSON même s'il y a du texte autour
        m = re.search(r"\[.*\]", text_resp, re.DOTALL)
        if m:
            text_resp = m.group(0)
        
        resultats = json.loads(text_resp)
        
        # Indexer les résultats par ID
        scores_map = {}
        for r in resultats:
            scores_map[r['id']] = {'score': r['score'], 'raison': r.get('raison', '')}
        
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
