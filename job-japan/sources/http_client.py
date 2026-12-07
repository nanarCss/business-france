# -*- coding: utf-8 -*-
"""Utilitaires HTTP partagés, extraction JSON-LD et nettoyage HTML."""

import json
import re
import time
from typing import Any
from urllib.parse import parse_qsl, urlencode, urlparse, urlunparse

import requests
from bs4 import BeautifulSoup

DEFAULT_HEADERS = {
    'User-Agent': (
        'Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) '
        'AppleWebKit/537.36 (KHTML, like Gecko) Chrome/131.0.0.0 Safari/537.36'
    ),
    'Accept': 'text/html,application/xhtml+xml,application/xml;q=0.9,*/*;q=0.8',
    'Accept-Language': 'en-US,en;q=0.9',
}

TRACKING_QUERY_PREFIXES = ('utm_', 'fbclid', 'gclid', 'trk', 'ref', 'refid', 'trackingid')


class BlockedOrRateLimitedError(RuntimeError):
    """Levée lorsque la cible bloque ou rate-limite la requête (403/429/999)."""

    def __init__(self, url: str, status_code: int):
        self.url = url
        self.status_code = status_code
        super().__init__(f'HTTP {status_code} sur {url}')


def create_session() -> requests.Session:
    """Crée une session HTTP configurée avec des en-têtes navigateur standard."""
    session = requests.Session()
    session.headers.update(DEFAULT_HEADERS)
    return session


def fetch_text(
    session: requests.Session,
    url: str,
    timeout: int = 20,
    retries: int = 2,
    backoff_base: float = 2.0,
) -> str:
    """Récupère le corps texte d'une URL avec retry sur erreurs réseau/5xx uniquement."""
    last_exc: Exception | None = None
    for attempt in range(retries + 1):
        try:
            resp = session.get(url, timeout=timeout)
            if resp.status_code in (403, 429, 999):
                raise BlockedOrRateLimitedError(url, resp.status_code)
            if resp.status_code >= 500:
                raise requests.HTTPError(f'HTTP {resp.status_code}', response=resp)
            resp.raise_for_status()
            return resp.text
        except BlockedOrRateLimitedError:
            raise
        except (requests.RequestException,) as exc:
            last_exc = exc
            if attempt < retries:
                time.sleep(backoff_base * (attempt + 1))
    raise RuntimeError(f'Échec requête {url}: {last_exc}')


def normalize_url(url: str) -> str:
    """Normalise une URL en retirant les paramètres de tracking et le fragment."""
    if not url:
        return ''
    parsed = urlparse(url.strip())
    kept_params = [
        (k, v)
        for k, v in parse_qsl(parsed.query, keep_blank_values=False)
        if not k.lower().startswith(TRACKING_QUERY_PREFIXES)
    ]
    path = parsed.path.rstrip('/') or '/'
    return urlunparse((
        parsed.scheme.lower(),
        parsed.netloc.lower(),
        path,
        '',
        urlencode(kept_params),
        '',
    ))


def html_to_text(raw_html: str) -> str:
    """Convertit un fragment HTML en texte lisible sans balises."""
    if not raw_html:
        return ''
    soup = BeautifulSoup(raw_html, 'html.parser')
    for tag in soup(['script', 'style', 'noscript']):
        tag.decompose()
    text = soup.get_text(separator='\n')
    lines = [re.sub(r'[ \t]+', ' ', line).strip() for line in text.splitlines()]
    return '\n'.join(line for line in lines if line)


def _iter_jsonld_objects(data: Any):
    if isinstance(data, dict):
        yield data
        graph = data.get('@graph')
        if isinstance(graph, list):
            for item in graph:
                yield from _iter_jsonld_objects(item)
    elif isinstance(data, list):
        for item in data:
            yield from _iter_jsonld_objects(item)


def extract_job_posting_jsonld(html_doc: str) -> dict[str, Any]:
    """Extrait le premier bloc Schema.org JobPosting depuis un document HTML."""
    soup = BeautifulSoup(html_doc or '', 'html.parser')
    for script in soup.find_all('script', attrs={'type': 'application/ld+json'}):
        raw = (script.string or script.get_text() or '').strip()
        if not raw:
            continue
        try:
            parsed = json.loads(raw)
        except json.JSONDecodeError:
            continue
        for obj in _iter_jsonld_objects(parsed):
            obj_type = obj.get('@type')
            if obj_type == 'JobPosting' or (isinstance(obj_type, list) and 'JobPosting' in obj_type):
                return obj
    return {}


def format_salary_range(min_val: Any, max_val: Any, currency: str = 'JPY') -> str:
    """Formate proprement une fourchette salariale (en millions de yens si JPY)."""
    def _num(v: Any) -> float | None:
        try:
            return float(v) if v not in (None, '', 0) else None
        except (TypeError, ValueError):
            return None

    low, high = _num(min_val), _num(max_val)
    if low is None and high is None:
        return ''

    symbol = '¥' if currency.upper() == 'JPY' else f'{currency.upper()} '
    is_jpy = currency.upper() == 'JPY'

    def _fmt(val: float) -> str:
        if is_jpy and val >= 1_000_000:
            millions = val / 1_000_000
            return f'{symbol}{millions:.1f}M'.replace('.0M', 'M')
        return f'{symbol}{int(val):,}'

    if low is not None and high is not None and low != high:
        return f'{_fmt(low)} - {_fmt(high)}'
    return _fmt(low if low is not None else high)  # type: ignore[arg-type]


def format_salary_from_jsonld(base_salary: Any) -> str:
    """Extrait la fourchette salariale depuis le champ baseSalary d'un JobPosting."""
    if not isinstance(base_salary, dict):
        return ''
    currency = str(base_salary.get('currency') or 'JPY')
    value = base_salary.get('value')
    if isinstance(value, dict):
        return format_salary_range(
            value.get('minValue') or value.get('value'),
            value.get('maxValue'),
            currency=currency,
        )
    return format_salary_range(value, None, currency=currency)


def format_location_from_jsonld(job_location: Any) -> str:
    """Extrait une chaîne de localisation lisible depuis jobLocation JSON-LD."""
    locs = job_location if isinstance(job_location, list) else [job_location]
    parts: list[str] = []
    for loc in locs:
        if not isinstance(loc, dict):
            continue
        addr = loc.get('address')
        if isinstance(addr, dict):
            locality = addr.get('addressLocality') or addr.get('addressRegion') or ''
            country = addr.get('addressCountry') or ''
            label = ', '.join(p for p in (locality, country) if p)
            if label and label not in parts:
                parts.append(label)
        elif isinstance(addr, str) and addr.strip():
            parts.append(addr.strip())
    return ' / '.join(parts)
