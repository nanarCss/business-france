# -*- coding: utf-8 -*-
"""Analyse IA via Gemini : pertinence DevOps/SysAdmin, aide au visa et niveau de japonais."""

import json
import os
import re
import time
from typing import Any

try:
    from google import genai
except ImportError:
    genai = None

from config import ALLOW_BASIC_JAPANESE, OVERSEAS_ONLY, PRIMARY_KEYWORD_RE

DEFAULT_MODELS = (
    'gemini-4-hydrogen',
    'gemini-3.5-flash-lite',
    'gemini-3.8-flash',
    'gemini-3.6-flash',
)

LOW_THINKING_MODELS = frozenset({
    'gemini-4-hydrogen',
    'gemini-4-neon',
    'gemini-4-carbon',
    'gemini-3.8-flash',
    'gemini-3.6-flash',
})

VALID_VISA = frozenset({'overseas_ok', 'japan_only', 'no_visa', 'unknown'})
VALID_JAPANESE = frozenset({'none', 'basic', 'required', 'unknown'})

ANALYSIS_RESPONSE_FORMAT = {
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
                        'visa_support': {
                            'type': 'string',
                            'enum': ['overseas_ok', 'japan_only', 'no_visa', 'unknown'],
                        },
                        'japanese_level': {
                            'type': 'string',
                            'enum': ['none', 'basic', 'required', 'unknown'],
                        },
                        'stack': {'type': 'string'},
                        'raison': {'type': 'string'},
                    },
                    'required': ['id', 'score', 'visa_support', 'japanese_level', 'stack', 'raison'],
                },
            }
        },
        'required': ['resultats'],
    },
}

PROFIL_CANDIDAT = """
Je suis un ingénieur systèmes Linux / DevOps / SRE / Cloud à la recherche d'un poste au Japon
dans un environnement anglophone (étranger-friendly), sans exigence de japonais.

COMPÉTENCES PRINCIPALES :
- Systèmes Linux : administration, hardening, troubleshooting, scripting, gestion de parcs serveurs
- DevOps & SRE : CI/CD (GitLab CI, GitHub Actions, Jenkins), IaC (Terraform, Ansible, Pulumi), ArgoCD
- Containers & Orchestration : Docker, Kubernetes, Helm
- Cloud : AWS, GCP, Azure
- Monitoring & Observabilité : Prometheus, Grafana, Datadog, ELK, Zabbix
- Scripting & Automation : Python, Bash, Go
- Réseau & Sécurité : TCP/IP, DNS, DHCP, firewalls, VPN, Nginx, HAProxy, IAM

POSTES CIBLÉS (par ordre de priorité) :
1. Administrateur Systèmes Linux / Systems Engineer / IT Infrastructure Engineer
2. DevOps Engineer / SRE / Platform Engineer
3. Cloud Engineer / Cloud Infrastructure Engineer
4. DevSecOps / Security Infrastructure Engineer
5. MLOps / Data Platform Engineer (orienté infra/cloud)

CRITÈRES IMPÉRATIFS :
- Environnement international / anglophone (pas de japonais requis)
- Aide au visa / relocation depuis l'étranger fortement valorisée
- Éviter : support utilisateur N1/helpdesk pur, postes purement fonctionnels/commerciaux, dev front/mobile pur sans infra.
"""


def _extract_analysis_json(text_resp: str) -> dict[int, dict[str, Any]]:
    """Extrait et normalise la carte d'analyse depuis la réponse texte du modèle."""
    cleaned = (text_resp or '').strip()
    if not cleaned:
        raise ValueError('Réponse Gemini vide')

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
        raise ValueError(f'Format JSON inattendu: {type(parsed).__name__}')

    parsed_map: dict[int, dict[str, Any]] = {}
    for row in items:
        if not isinstance(row, dict) or 'id' not in row or 'score' not in row:
            continue
        idx = int(row['id'])
        visa = str(row.get('visa_support') or 'unknown').lower()
        jp = str(row.get('japanese_level') or 'unknown').lower()
        parsed_map[idx] = {
            'score': max(0, min(100, int(round(float(row['score']))))),
            'visa_support': visa if visa in VALID_VISA else 'unknown',
            'japanese_level': jp if jp in VALID_JAPANESE else 'unknown',
            'stack': str(row.get('stack') or '')[:80].strip(),
            'raison': str(row.get('raison') or '')[:160].strip(),
        }
    if not parsed_map:
        raise ValueError('Aucun résultat exploitable retourné par Gemini')
    return parsed_map


def _is_transient_quota_error(error: Exception) -> bool:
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


def heuristic_score(job: dict[str, Any]) -> dict[str, Any]:
    """Score déterministe de secours si Gemini est désactivé ou indisponible."""
    title = job.get('title', '')
    desc = job.get('description', '')
    tags = ' '.join(job.get('tags', []))

    title_hits = len(set(m.lower() for m in PRIMARY_KEYWORD_RE.findall(title)))
    body_hits = len(set(m.lower() for m in PRIMARY_KEYWORD_RE.findall(f'{tags} {desc[:2000]}')))
    score = 35 + min(30, title_hits * 15) + min(25, body_hits * 4)

    if job.get('visa_status') == 'overseas_ok':
        score += 10
    elif job.get('visa_status') in ('japan_only', 'no_visa'):
        score -= 10
    if job.get('japanese_level') == 'none':
        score += 5

    found_stack = []
    seen_stack = set()
    for m in PRIMARY_KEYWORD_RE.findall(f'{title} {tags} {desc[:1200]}'):
        low = m.lower()
        if low not in seen_stack:
            seen_stack.add(low)
            found_stack.append(m)
        if len(found_stack) >= 5:
            break

    enriched = dict(job)
    enriched['score_ia'] = max(0, min(100, score))
    enriched['stack_ia'] = ', '.join(found_stack)
    enriched['raison_ia'] = 'Tri heuristique mots-clés DevOps/SysAdmin'
    return enriched


def _build_batch_prompt(batch: list[dict[str, Any]]) -> str:
    blocks = []
    for i, job in enumerate(batch):
        blocks.append(
            f"ID {i}:\n"
            f"Source: {job.get('source', '')}\n"
            f"Titre: {job.get('title', '')}\n"
            f"Entreprise: {job.get('company', '')}\n"
            f"Lieu: {job.get('location', '')}\n"
            f"Tags: {', '.join(job.get('tags', []))}\n"
            f"Visa connu: {job.get('visa_status', 'unknown')} | Japonais connu: {job.get('japanese_level', 'unknown')}\n"
            f"Description: {(job.get('description') or '')[:1200]}\n"
        )
    offres_text = '\n'.join(blocks)
    return f"""
Voici une liste d'offres d'emploi IT au Japon et mon profil.

MON PROFIL:
{PROFIL_CANDIDAT}

TACHE:
Pour chaque offre, retourne :
1. "score" (0 à 100) selon l'alignement SysAdmin Linux / DevOps / SRE / Cloud + environnement anglophone + visa.
2. "visa_support" :
   - "overseas_ok" si l'offre sponsorise le visa / accepte les candidats depuis l'étranger / propose relocation
   - "japan_only" si réservé aux résidents déjà au Japon
   - "no_visa" si l'offre indique explicitement aucun sponsoring visa
   - "unknown" si non mentionné
3. "japanese_level" :
   - "none" si anglais uniquement / pas de japonais requis / japonais optionnel ("plus", "bonus")
   - "basic" si japonais conversationnel / basique souhaité
   - "required" si japonais business, courant, natif ou JLPT N1/N2 exigé
   - "unknown" si non précisé
4. "stack" : 3 à 5 technos clés (ex: "AWS, Kubernetes, Terraform, Linux").
5. "raison" : justification synthétique en français (max 15 mots).

Retourne UNIQUEMENT un JSON valide avec la clé "resultats".

LISTE DES OFFRES:
{offres_text}
""".strip()


def _call_gemini(client: Any, model_name: str, prompt: str) -> str:
    if hasattr(client, 'interactions'):
        kwargs: dict[str, Any] = {
            'model': model_name,
            'input': prompt,
            'store': False,
            'response_format': ANALYSIS_RESPONSE_FORMAT,
        }
        if model_name in LOW_THINKING_MODELS:
            kwargs['generation_config'] = {'thinking_level': 'low'}
        interaction = client.interactions.create(**kwargs)
        if getattr(interaction, 'status', None) == 'failed':
            raise RuntimeError(f'Interaction en échec ({model_name}): {getattr(interaction, "errors", None)}')
        return interaction.output_text
    response = client.models.generate_content(model=model_name, contents=prompt)
    return response.text


def _analyze_batch(client: Any, model_candidates: list[str], batch: list[dict[str, Any]]) -> dict[int, dict[str, Any]]:
    prompt = _build_batch_prompt(batch)
    last_error: Exception | None = None

    for model_name in model_candidates:
        for attempt in range(2):
            try:
                print(f'🤖 Modèle : {model_name} (lot de {len(batch)})')
                text_resp = _call_gemini(client, model_name, prompt)
                return _extract_analysis_json(text_resp)
            except Exception as exc:
                last_error = exc
                print(f'⚠️ Erreur Gemini ({model_name}) : {str(exc)[:250]}')
                if _is_transient_quota_error(exc) and attempt == 0:
                    match = re.search(
                        r'(?:seconds:\s*|retry(?:\s+after|\s+in)?\s*)(\d+)',
                        str(exc),
                        re.IGNORECASE,
                    )
                    wait = int(match.group(1)) + 2 if match else 45
                    if wait > 120:
                        break
                    print(f'⏳ Attente {wait}s avant nouvel essai...')
                    time.sleep(wait)
                else:
                    break
    raise last_error or RuntimeError('Aucun modèle Gemini disponible')


def _should_keep_after_analysis(
    job: dict[str, Any],
    *,
    overseas_only: bool,
    allow_basic_japanese: bool,
) -> bool:
    jp = job.get('japanese_level', 'unknown')
    if jp == 'required':
        return False
    if jp == 'basic' and not allow_basic_japanese:
        return False
    if overseas_only and job.get('visa_status') != 'overseas_ok':
        return False
    return True


def analyze_and_filter_jobs(
    jobs: list[dict[str, Any]],
    *,
    use_ai: bool = True,
    batch_size: int = 15,
    overseas_only: bool | None = None,
    allow_basic_japanese: bool | None = None,
) -> list[dict[str, Any]]:
    """Analyse les offres avec Gemini (ou heuristique), filtre le japonais requis et trie par score."""
    if not jobs:
        return []

    strict_overseas = OVERSEAS_ONLY if overseas_only is None else overseas_only
    allow_basic_jp = ALLOW_BASIC_JAPANESE if allow_basic_japanese is None else allow_basic_japanese

    api_key = os.getenv('GEMINI_API_KEY')
    can_use_ai = use_ai and bool(api_key) and genai is not None

    if not can_use_ai:
        if use_ai and not api_key:
            print('⚠️ Pas de clé GEMINI_API_KEY, bascule sur le scoring heuristique.')
        scored = [heuristic_score(j) for j in jobs]
        filtered = [
            j for j in scored
            if _should_keep_after_analysis(
                j, overseas_only=strict_overseas, allow_basic_japanese=allow_basic_jp
            )
        ]
        return sorted(filtered, key=lambda x: x.get('score_ia', 0), reverse=True)

    print(f'🤖 Analyse IA de {len(jobs)} offre(s)...')
    client = genai.Client(api_key=api_key)
    model_candidates = list(dict.fromkeys(
        m for m in [os.getenv('GEMINI_MODEL'), *DEFAULT_MODELS] if m
    ))

    analyzed: list[dict[str, Any]] = []
    for start in range(0, len(jobs), batch_size):
        batch = jobs[start:start + batch_size]
        try:
            analysis_map = _analyze_batch(client, model_candidates, batch)
        except Exception as exc:
            print(f'❌ Gemini indisponible sur ce lot ({exc}), fallback heuristique.')
            analyzed.extend(heuristic_score(j) for j in batch)
            continue

        for idx, job in enumerate(batch):
            enriched = dict(job)
            ai_info = analysis_map.get(idx)
            if not ai_info:
                analyzed.append(heuristic_score(enriched))
                continue

            enriched['score_ia'] = ai_info['score']
            enriched['stack_ia'] = ai_info['stack']
            enriched['raison_ia'] = ai_info['raison']
            # Priorité aux métadonnées déterministes du site source quand elles existent
            if enriched.get('visa_status', 'unknown') == 'unknown':
                enriched['visa_status'] = ai_info['visa_support']
            if enriched.get('japanese_level', 'unknown') == 'unknown':
                enriched['japanese_level'] = ai_info['japanese_level']
            analyzed.append(enriched)

    kept = [
        j for j in analyzed
        if _should_keep_after_analysis(
            j, overseas_only=strict_overseas, allow_basic_japanese=allow_basic_jp
        )
    ]
    dropped = len(analyzed) - len(kept)
    if dropped:
        print(f'🧹 {dropped} offre(s) écartée(s) après vérification IA (japonais/visa)')

    kept_sorted = sorted(kept, key=lambda x: x.get('score_ia', 0), reverse=True)
    for j in kept_sorted[:5]:
        print(
            f"  🏆 {j.get('score_ia', 0)}/100 [{j.get('source')}] "
            f"{j.get('title', '')[:42]} | visa={j.get('visa_status')} | jp={j.get('japanese_level')}"
        )
    return kept_sorted
