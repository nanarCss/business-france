# -*- coding: utf-8 -*-
"""Configuration, critères de filtrage et paramètres d'exécution pour job-japan."""

import os
import re


def env_str(name: str, default: str = '') -> str:
    value = os.getenv(name)
    return value if value not in (None, '') else default


def env_bool(name: str, default: bool = False) -> bool:
    raw = os.getenv(name)
    if raw in (None, ''):
        return default
    return raw.strip().lower() in {'1', 'true', 'yes', 'on'}


DB_FILE = env_str('DB_FILE', 'jobs_japan.db')

# Filtrage langue & visa
OVERSEAS_ONLY = env_bool('OVERSEAS_ONLY', False)
ALLOW_BASIC_JAPANESE = env_bool('ALLOW_BASIC_JAPANESE', False)

# Sources actives par défaut
ENABLED_SOURCES_DEFAULT = ('tokyodev', 'japandev', 'relocateme', 'linkedin')

# Requêtes LinkedIn Guest API (ciblées SysAdmin / DevOps / SRE / Cloud)
LINKEDIN_QUERIES = (
    'DevOps',
    'Site Reliability Engineer',
    'System Administrator',
    'Linux',
    'Infrastructure Engineer',
    'Cloud Engineer',
    'Platform Engineer',
)
LINKEDIN_TIME_WINDOW = env_str('LINKEDIN_TIME_WINDOW', 'r604800')  # 7 derniers jours
LINKEDIN_MAX_PAGES = int(env_str('LINKEDIN_MAX_PAGES', '2'))

# Mots-clés cœur de cible : Admin Système Linux / DevOps / SRE / Cloud / Infra
PRIMARY_TECH_KEYWORDS = (
    # DevOps / SRE / Platform / GitOps
    'devops', 'dev ops', 'devsecops', 'sre', 'site reliability',
    'reliability engineer', 'platform engineer', 'infrastructure engineer',
    'cloud engineer', 'cloud architect', 'cloud platform', 'cloud infrastructure',
    'release engineer', 'build engineer', 'automation engineer',
    'ci/cd', 'cicd', 'continuous integration', 'continuous delivery',
    'gitops', 'argocd', 'fluxcd', 'jenkins', 'github actions', 'gitlab ci',
    'terraform', 'opentofu', 'pulumi', 'infrastructure as code', 'iac',
    # Containers / Orchestration
    'kubernetes', 'k8s', 'docker', 'helm', 'eks', 'gke', 'aks', 'openshift',
    'container', 'microservices',
    # Admin Systèmes / Linux / Ops / Réseau
    'sysadmin', 'sys admin', 'sysops', 'system administrator', 'systems administrator',
    'system engineer', 'systems engineer', 'linux engineer', 'linux administrator',
    'linux', 'unix', 'rhel', 'red hat', 'debian', 'ubuntu', 'centos', 'rocky linux',
    'ansible', 'puppet', 'chef', 'saltstack',
    'vmware', 'proxmox', 'kvm', 'virtualization',
    'network engineer', 'netops', 'noc', 'tcp/ip', 'bgp', 'dns', 'dhcp',
    'firewall', 'vpn', 'nginx', 'haproxy', 'load balancer', 'reverse proxy',
    'active directory', 'ldap', 'kerberos',
    'production engineer', 'operations engineer', 'ops engineer', 'corporate it',
    # Cloud & Observabilité & SecOps & MLOps
    'aws', 'gcp', 'google cloud', 'azure',
    'observability', 'monitoring', 'prometheus', 'grafana', 'datadog',
    'opentelemetry', 'elk', 'splunk', 'zabbix', 'nagios',
    'secops', 'cloud security', 'security engineer', 'information security',
    'mlops', 'data platform',
)

# Mots-clés forts pour pré-filtrer un titre seul (LinkedIn / titres génériques)
STRONG_TITLE_KEYWORDS = (
    'devops', 'devsecops', 'dev ops', 'sre', 'site reliability', 'reliability engineer',
    'sysadmin', 'sys admin', 'sysops', 'system administrator', 'systems administrator',
    'system engineer', 'systems engineer', 'linux', 'infrastructure', 'infra',
    'platform engineer', 'cloud platform', 'cloud engineer', 'cloud architect',
    'cloud infrastructure', 'network engineer', 'netops', 'noc',
    'kubernetes', 'k8s', 'terraform', 'ansible', 'operations engineer', 'ops engineer',
    'production engineer', 'corporate it', 'it engineer', 'it specialist',
    'mlops', 'secops', 'security engineer', 'information security',
    'database administrator', 'dba', 'build engineer', 'release engineer',
)

# Intitulés hors cible (ignorés sauf mention explicite DevOps/SRE/SysAdmin/Cloud/Infra)
EXCLUDED_TITLE_KEYWORDS = (
    'frontend', 'front-end', 'ios', 'android', 'mobile', 'flutter', 'react native',
    'fullstack', 'full-stack', 'full stack',
    'ui/ux', 'ux designer', 'product designer', 'graphic designer',
    'product manager', 'project manager', 'program manager', 'engineering manager',
    'scrum master', 'agile coach', 'tech lead',
    'data analyst', 'data scientist', 'qa engineer', 'sdet', 'test engineer',
    'game developer', 'unity', 'unreal', 'embedded', 'firmware', 'mechanical',
    'hardware engineer', 'electrical', 'robotics', 'autonomous driving',
    'sales', 'business development', 'marketing', 'recruiter', 'talent acquisition',
    'account executive', 'customer success', 'english teacher', 'translator',
    'interpreter', 'helpdesk', 'service desk', 'intern', 'internship',
)

# Sous-ensemble strict pour autoriser un titre normalement exclu (ex: Engineering Manager - DevOps)
OVERRIDE_TITLE_KEYWORDS = (
    'devops', 'devsecops', 'sre', 'site reliability', 'sysadmin', 'sys admin',
    'system administrator', 'systems administrator', 'infrastructure',
    'cloud platform', 'platform engineer', 'mlops', 'linux',
)

# Mots-clés d'infrastructure dans les tags/descriptions pour départager les titres génériques
INFRA_DESCRIPTION_KEYWORDS = (
    'devops', 'sre', 'site reliability', 'sysadmin', 'system administrator',
    'systems administrator', 'linux administration', 'kubernetes', 'terraform',
    'ansible', 'ci/cd', 'infrastructure as code', 'cloud infrastructure',
    'prometheus', 'grafana', 'argocd', 'mlops', 'devsecops',
)

# Indices textuels de japonais requis vs non requis
NO_JAPANESE_PATTERNS = (
    r'\bno japanese(?: language)?(?: skill| skills| ability| proficiency)?(?: is)? required\b',
    r'\bjapanese(?: language)?(?: skill| skills| ability| proficiency)?(?: is)? not required\b',
    r'\bdoes not require japanese\b',
    r'\bwithout japanese\b',
    r'\bzero japanese\b',
    r'\benglish[- ]only\b',
    r'\bjapanese is (?:a )?(?:plus|bonus|nice to have|optional)\b',
    r'\bjapanese not needed\b',
)

JAPANESE_REQUIRED_PATTERNS = (
    r'\bjlpt\s*n[12]\b',
    r'\bn[12]\s*(?:or above|equivalent|level)?\s*japanese\b',
    r'\bbusiness[- ]level japanese(?: is)?(?: required| mandatory| must)\b',
    r'\bfluent japanese(?: is)?(?: required| mandatory| must)\b',
    r'\bnative japanese(?: is)?(?: required| mandatory| must)\b',
    r'\bconversational japanese(?: is)?(?: required| mandatory)\b',
    r'\bjapanese proficiency(?: is)? required\b',
    r'\bmust speak japanese\b',
    r'\brequire(?:s|d)? (?:business|fluent|native|conversational) japanese\b',
    r'日本語必須',
    r'ビジネスレベル.*日本語',
    r'日本語.*ビジネスレベル',
    r'日本語能力.*必須',
)

EMAIL_CONFIG = {
    'from': env_str('EMAIL_FROM', ''),
    'sender_name': env_str('EMAIL_SENDER_NAME', 'Japan DevOps Jobs'),
    'to': env_str('EMAIL_TO', ''),
    'password': env_str('EMAIL_PASSWORD', ''),
    'smtp_server': env_str('SMTP_SERVER', 'smtp.gmail.com'),
    'smtp_port': int(env_str('SMTP_PORT', '587')),
}


def compile_word_pattern(keywords: tuple[str, ...]) -> re.Pattern[str]:
    """Compile une regex combinée avec bornes de mots pour matcher efficacement."""
    escaped = sorted((re.escape(kw) for kw in keywords), key=len, reverse=True)
    return re.compile(r'(?<![a-z0-9])(?:' + '|'.join(escaped) + r')(?![a-z0-9])', re.IGNORECASE)


PRIMARY_KEYWORD_RE = compile_word_pattern(PRIMARY_TECH_KEYWORDS)
STRONG_TITLE_RE = compile_word_pattern(STRONG_TITLE_KEYWORDS)
EXCLUDED_TITLE_RE = compile_word_pattern(EXCLUDED_TITLE_KEYWORDS)
OVERRIDE_TITLE_RE = compile_word_pattern(OVERRIDE_TITLE_KEYWORDS)
INFRA_DESC_RE = compile_word_pattern(INFRA_DESCRIPTION_KEYWORDS)
NO_JAPANESE_RE = re.compile('|'.join(NO_JAPANESE_PATTERNS), re.IGNORECASE)
JAPANESE_REQUIRED_RE = re.compile('|'.join(JAPANESE_REQUIRED_PATTERNS), re.IGNORECASE)


def is_relevant_title(title: str) -> bool:
    """Pré-filtre rapide d'un intitulé pour SysAdmin / DevOps / SRE / Cloud."""
    if not title:
        return False
    if OVERRIDE_TITLE_RE.search(title):
        return True
    if EXCLUDED_TITLE_RE.search(title):
        return False
    return bool(STRONG_TITLE_RE.search(title))


def is_relevant_job(title: str, description: str = '', tags: list[str] | None = None) -> bool:
    """Vérifie si une offre correspond au périmètre SysAdmin / DevOps / Cloud."""
    title_str = title or ''
    if OVERRIDE_TITLE_RE.search(title_str):
        return True
    if EXCLUDED_TITLE_RE.search(title_str):
        return False
    if STRONG_TITLE_RE.search(title_str):
        return True
    # Titre générique (ex: "Software Engineer") : exiger un signal infra explicite dans tags ou >=2 signaux dans description
    tag_text = ' '.join(tags or [])
    if INFRA_DESC_RE.search(tag_text):
        return True
    desc_hits = {m.lower() for m in INFRA_DESC_RE.findall((description or '')[:2500])}
    return len(desc_hits) >= 2


def detect_japanese_requirement(text: str) -> str:
    """Détecte de façon déterministe si du japonais est requis dans un texte.

    Retourne: 'none' | 'required' | 'unknown'
    """
    if not text:
        return 'unknown'
    # Vérifier d'abord les mentions explicites négatives/optionnelles pour éviter les faux positifs.
    cleaned = NO_JAPANESE_RE.sub(' ', text)
    if JAPANESE_REQUIRED_RE.search(cleaned):
        return 'required'
    if NO_JAPANESE_RE.search(text):
        return 'none'
    return 'unknown'
