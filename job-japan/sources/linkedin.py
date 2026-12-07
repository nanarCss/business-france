# -*- coding: utf-8 -*-
"""Scraper LinkedIn Jobs via l'endpoint public jobs-guest (mode résilient)."""

import os
import random
import re
import time
from typing import Any
from urllib.parse import urlencode

from bs4 import BeautifulSoup

from config import (
    LINKEDIN_MAX_PAGES,
    LINKEDIN_QUERIES,
    LINKEDIN_TIME_WINDOW,
    detect_japanese_requirement,
    is_relevant_job,
    is_relevant_title,
)
from db import JobDatabase
from sources import make_job
from sources.http_client import (
    BlockedOrRateLimitedError,
    create_session,
    fetch_text,
    html_to_text,
)

SEARCH_ENDPOINT = 'https://www.linkedin.com/jobs-guest/jobs/api/seeMoreJobPostings/search'
DETAIL_ENDPOINT = 'https://www.linkedin.com/jobs-guest/jobs/api/jobPosting/{job_id}'


def _polite_pause(base: float = 1.8) -> None:
    time.sleep(base + random.uniform(0.3, 1.0))


def parse_search_cards(html_doc: str) -> list[dict[str, str]]:
    """Parse les cartes HTML retournées par seeMoreJobPostings/search."""
    soup = BeautifulSoup(html_doc or '', 'html.parser')
    cards: list[dict[str, str]] = []
    seen_ids: set[str] = set()

    for li in soup.select('li'):
        card_div = li.select_one('[data-entity-urn]')
        urn = card_div.get('data-entity-urn', '') if card_div else ''
        m_id = re.search(r'jobPosting:(\d+)', urn)
        if not m_id:
            link_el = li.select_one('a.base-card__full-link, a[href*="/jobs/view/"]')
            href = link_el.get('href', '') if link_el else ''
            m_id = re.search(r'/jobs/view/[^/?]*-(\d+)|/jobs/view/(\d+)', href)
        if not m_id:
            continue

        job_id = next((g for g in m_id.groups() if g), '')
        if not job_id or job_id in seen_ids:
            continue
        seen_ids.add(job_id)

        title_el = li.select_one('h3.base-search-card__title')
        company_el = li.select_one('h4.base-search-card__subtitle')
        loc_el = li.select_one('span.job-search-card__location')
        time_el = li.select_one('time')

        title = title_el.get_text(' ', strip=True) if title_el else ''
        if not title:
            continue

        cards.append({
            'job_id': job_id,
            'url': f'https://www.linkedin.com/jobs/view/{job_id}',
            'title': title,
            'company': company_el.get_text(' ', strip=True) if company_el else '',
            'location': loc_el.get_text(' ', strip=True) if loc_el else 'Japan',
            'posted_at': (time_el.get('datetime') or '')[:10] if time_el else '',
        })
    return cards


def parse_detail_html(html_doc: str, card: dict[str, str]) -> dict[str, Any]:
    """Parse la fiche détaillée LinkedIn /jobs-guest/jobs/api/jobPosting/{id}."""
    soup = BeautifulSoup(html_doc or '', 'html.parser')
    desc_el = soup.select_one('.show-more-less-html__markup, .description__text')
    description = html_to_text(str(desc_el)) if desc_el else html_to_text(html_doc)

    tags: list[str] = []
    for item in soup.select('.description__job-criteria-item'):
        val = item.select_one('.description__job-criteria-text')
        if val:
            txt = val.get_text(' ', strip=True)
            if txt:
                tags.append(txt)

    japanese_level = detect_japanese_requirement(f"{card.get('title', '')}\n{description}")
    lower_desc = description.lower()
    if any(p in lower_desc for p in ('visa sponsorship', 'sponsor visa', 'relocation support', 'overseas applicants')):
        visa_status = 'overseas_ok'
    elif any(p in lower_desc for p in ('no visa sponsorship', 'unable to sponsor', 'must currently reside in japan', 'valid visa to work in japan')):
        visa_status = 'japan_only'
    else:
        visa_status = 'unknown'

    return make_job(
        source='linkedin',
        url=card['url'],
        title=card['title'],
        company=card.get('company', ''),
        location=card.get('location', 'Japan'),
        description=description[:4000],
        salary='',
        remote_policy='',
        visa_status=visa_status,
        japanese_level=japanese_level,
        tags=tags[:6],
        posted_at=card.get('posted_at', ''),
    )


def scrape(db: JobDatabase | None = None) -> list[dict[str, Any]]:
    """Récupère les offres récentes sur LinkedIn Japon (tolérant aux 429/999)."""
    print('🌐 [LinkedIn] Récupération des offres (guest API)...')
    session = create_session()
    max_details = int(os.getenv('LINKEDIN_MAX_DETAILS', '25'))

    candidate_cards: dict[str, dict[str, str]] = {}
    blocked = False

    for query in LINKEDIN_QUERIES:
        if blocked:
            break
        for page_idx in range(LINKEDIN_MAX_PAGES):
            params = urlencode({
                'keywords': query,
                'location': 'Japan',
                'f_TPR': LINKEDIN_TIME_WINDOW,
                'start': page_idx * 25,
            })
            url = f'{SEARCH_ENDPOINT}?{params}'
            try:
                html_doc = fetch_text(session, url, retries=1)
            except BlockedOrRateLimitedError as exc:
                print(f'  ⚠️ [LinkedIn] Limité/bloqué ({exc.status_code}), arrêt propre de LinkedIn.')
                blocked = True
                break
            except Exception as exc:
                print(f'  ⚠️ [LinkedIn] Erreur recherche "{query}": {exc}')
                break

            cards = parse_search_cards(html_doc)
            if not cards:
                break
            for c in cards:
                candidate_cards.setdefault(c['url'], c)
            _polite_pause(1.2)

    results: list[dict[str, Any]] = []
    cache_updates: list[tuple[str, str, str]] = []
    detail_fetches = 0

    for url, card in candidate_cards.items():
        if db and db.is_url_cached(url):
            continue
        if not is_relevant_title(card['title']):
            cache_updates.append((url, 'linkedin', 'filtered_out'))
            continue
        if detail_fetches >= max_details:
            break

        detail_url = DETAIL_ENDPOINT.format(job_id=card['job_id'])
        try:
            _polite_pause(1.8)
            detail_html = fetch_text(session, detail_url, retries=1)
            detail_fetches += 1
        except BlockedOrRateLimitedError as exc:
            print(f'  ⚠️ [LinkedIn] Rate-limit détail ({exc.status_code}), fin de récupération LinkedIn.')
            cache_updates.append((url, 'linkedin', 'error'))
            break
        except Exception as exc:
            print(f'  ⚠️ [LinkedIn] Erreur détail {url}: {exc}')
            cache_updates.append((url, 'linkedin', 'error'))
            continue

        job = parse_detail_html(detail_html, card)
        if job['japanese_level'] == 'required':
            cache_updates.append((url, 'linkedin', 'japanese_required'))
            continue
        if not is_relevant_job(job['title'], job['description'], job['tags']):
            cache_updates.append((url, 'linkedin', 'filtered_out'))
            continue

        results.append(job)
        cache_updates.append((url, 'linkedin', 'matched'))

    if db and cache_updates:
        db.mark_urls_seen(cache_updates)

    print(f'✅ [LinkedIn] {len(results)} offre(s) candidate(s) ({len(candidate_cards)} carte(s) vue(s))')
    return results
