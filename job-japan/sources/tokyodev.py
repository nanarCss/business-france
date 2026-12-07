# -*- coding: utf-8 -*-
"""Scraper TokyoDev (https://www.tokyodev.com) : offres anglophones & info visa explicite."""

import re
import time
from typing import Any
from urllib.parse import urljoin

from bs4 import BeautifulSoup

from config import (
    ALLOW_BASIC_JAPANESE,
    EXCLUDED_TITLE_RE,
    OVERRIDE_TITLE_RE,
    detect_japanese_requirement,
    is_relevant_job,
    is_relevant_title,
)
from db import JobDatabase
from sources import make_job
from sources.http_client import (
    create_session,
    extract_job_posting_jsonld,
    fetch_text,
    format_location_from_jsonld,
    format_salary_from_jsonld,
    html_to_text,
    normalize_url,
)

BASE_URL = 'https://www.tokyodev.com'
LISTING_PATHS = (
    '/jobs/no-japanese-required',
    '/jobs/devops',
    '/jobs/it-infrastructure',
    '/jobs/mlops',
    '/jobs/information-security',
)

INFRA_TAG_HINTS = frozenset({
    'devops', 'it infrastructure', 'mlops',
    'information security', 'database administration', 'kubernetes',
})


def _extract_company_name(job_anchor: Any) -> str:
    for parent in job_anchor.parents:
        comp_link = parent.find('a', href=re.compile(r'^/companies/[^/]+$'))
        if comp_link:
            name = comp_link.get_text(' ', strip=True)
            if name:
                return name
    return ''


def _parse_card_tags(card: Any) -> tuple[list[str], str, str, str]:
    raw_tags = [
        a.get_text(' ', strip=True).removesuffix(' jobs').strip()
        for a in card.select('a.tag')
    ] if card else []

    lower_tags = {t.lower() for t in raw_tags}
    if 'no japanese required' in lower_tags:
        japanese_level = 'none'
    elif 'basic japanese' in lower_tags:
        japanese_level = 'basic'
    elif any('japanese' in t and 'required' in t for t in lower_tags):
        japanese_level = 'required'
    else:
        japanese_level = 'unknown'

    if 'apply from abroad' in lower_tags:
        visa_status = 'overseas_ok'
    elif 'japan residents only' in lower_tags:
        visa_status = 'japan_only'
    else:
        visa_status = 'unknown'

    remote_policy = ''
    for label in ('Fully remote', 'Partially remote', 'On-site'):
        if label.lower() in lower_tags:
            remote_policy = label
            break

    return raw_tags, japanese_level, visa_status, remote_policy


def parse_listing_html(html_doc: str, source_path: str = '') -> list[dict[str, Any]]:
    """Parse une page de liste TokyoDev et extrait les cartes d'offres."""
    soup = BeautifulSoup(html_doc or '', 'html.parser')
    candidates: list[dict[str, Any]] = []
    seen_urls: set[str] = set()

    for anchor in soup.select('a[href^="/companies/"][href*="/jobs/"]'):
        href = anchor.get('href') or ''
        url = normalize_url(urljoin(BASE_URL, href))
        if not url or url in seen_urls:
            continue
        seen_urls.add(url)

        title = anchor.get_text(' ', strip=True)
        card = anchor.find_parent('div', class_='relative')
        tags, japanese_level, visa_status, remote_policy = _parse_card_tags(card)
        if source_path == '/jobs/no-japanese-required' and japanese_level == 'unknown':
            japanese_level = 'none'

        candidates.append({
            'url': url,
            'title': title,
            'company': _extract_company_name(anchor),
            'tags': tags,
            'japanese_level': japanese_level,
            'visa_status': visa_status,
            'remote_policy': remote_policy,
        })
    return candidates


def parse_job_detail(html_doc: str, card: dict[str, Any]) -> dict[str, Any]:
    """Complète une carte TokyoDev avec le JSON-LD et les indices de la page détail."""
    jld = extract_job_posting_jsonld(html_doc)
    description = html_to_text(str(jld.get('description') or ''))
    if not description:
        soup = BeautifulSoup(html_doc or '', 'html.parser')
        main = soup.find('main') or soup
        description = html_to_text(str(main))[:3500]

    org = jld.get('hiringOrganization')
    company = card.get('company') or (org.get('name', '') if isinstance(org, dict) else '')
    location = format_location_from_jsonld(jld.get('jobLocation')) or 'Japan'
    salary = format_salary_from_jsonld(jld.get('baseSalary'))
    posted_at = str(jld.get('datePosted') or '')[:10]

    japanese_level = card.get('japanese_level', 'unknown')
    if japanese_level == 'unknown':
        japanese_level = detect_japanese_requirement(description)

    visa_status = card.get('visa_status', 'unknown')
    lower_doc = (html_doc or '').lower()
    if visa_status == 'unknown':
        if 'apply from abroad' in lower_doc:
            visa_status = 'overseas_ok'
        elif 'japan residents only' in lower_doc:
            visa_status = 'japan_only'

    return make_job(
        source='tokyodev',
        url=card['url'],
        title=str(jld.get('title') or card.get('title') or ''),
        company=company,
        location=location,
        description=description[:4000],
        salary=salary,
        remote_policy=card.get('remote_policy', ''),
        visa_status=visa_status,
        japanese_level=japanese_level,
        tags=card.get('tags', []),
        posted_at=posted_at,
    )


def _is_candidate_card(card: dict[str, Any]) -> bool:
    jp = card.get('japanese_level', 'unknown')
    if jp == 'required' or (jp == 'basic' and not ALLOW_BASIC_JAPANESE):
        return False
    title = card.get('title', '')
    if OVERRIDE_TITLE_RE.search(title):
        return True
    if EXCLUDED_TITLE_RE.search(title):
        return False
    lower_tags = {t.lower() for t in card.get('tags', [])}
    if lower_tags & INFRA_TAG_HINTS:
        return True
    return is_relevant_title(title)


def scrape(db: JobDatabase | None = None) -> list[dict[str, Any]]:
    """Récupère les offres DevOps/SysAdmin sans japonais sur TokyoDev."""
    print('🌐 [TokyoDev] Récupération des offres...')
    session = create_session()
    merged_cards: dict[str, dict[str, Any]] = {}

    for path in LISTING_PATHS:
        url = urljoin(BASE_URL, path)
        html_doc = fetch_text(session, url)
        for card in parse_listing_html(html_doc, source_path=path):
            existing = merged_cards.get(card['url'])
            if existing is None:
                merged_cards[card['url']] = card
            else:
                # Préserver le tag japonais/visa le plus informatif
                if existing['japanese_level'] == 'unknown':
                    existing['japanese_level'] = card['japanese_level']
                if existing['visa_status'] == 'unknown':
                    existing['visa_status'] = card['visa_status']

    results: list[dict[str, Any]] = []
    cache_updates: list[tuple[str, str, str]] = []

    for url, card in merged_cards.items():
        if db and db.is_url_cached(url):
            continue
        if not _is_candidate_card(card):
            cache_updates.append((url, 'tokyodev', 'filtered_out'))
            continue

        try:
            detail_html = fetch_text(session, url)
            job = parse_job_detail(detail_html, card)
            time.sleep(0.3)
        except Exception as exc:
            print(f'  ⚠️ [TokyoDev] Erreur détail {url}: {exc}')
            cache_updates.append((url, 'tokyodev', 'error'))
            continue

        if job['japanese_level'] == 'required' or (
            job['japanese_level'] == 'basic' and not ALLOW_BASIC_JAPANESE
        ):
            cache_updates.append((url, 'tokyodev', 'japanese_required'))
            continue

        if not is_relevant_job(job['title'], job['description'], job['tags']):
            cache_updates.append((url, 'tokyodev', 'filtered_out'))
            continue

        results.append(job)
        cache_updates.append((url, 'tokyodev', 'matched'))

    if db and cache_updates:
        db.mark_urls_seen(cache_updates)

    print(f'✅ [TokyoDev] {len(results)} offre(s) candidate(s)')
    return results
