# -*- coding: utf-8 -*-
"""Scraper Relocate.me (https://relocate.me) : offres Japon avec sponsoring visa."""

import re
import time
from typing import Any
from urllib.parse import urljoin

from bs4 import BeautifulSoup

from config import detect_japanese_requirement, is_relevant_job, is_relevant_title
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

BASE_URL = 'https://relocate.me'
SEARCH_URL = 'https://relocate.me/international-jobs?country=Japan&page={page}'


def parse_listing_html(html_doc: str) -> tuple[list[dict[str, str]], bool]:
    """Extrait les cartes d'offres et indique si une page suivante existe."""
    soup = BeautifulSoup(html_doc or '', 'html.parser')
    cards: list[dict[str, str]] = []
    seen: set[str] = set()

    for card in soup.select('div.job-card'):
        link = card.select_one('.job-card__title a')
        if not link:
            continue
        href = link.get('href') or ''
        url = normalize_url(urljoin(BASE_URL, href))
        if not url or url in seen:
            continue
        seen.add(url)

        bold = link.find('b')
        title = bold.get_text(' ', strip=True) if bold else link.get_text(' ', strip=True)
        title = re.sub(r'\s+in\s+[A-Za-z\s,]+$', '', title).strip()

        preview_el = card.select_one('.job-card__preview')
        preview = preview_el.get_text(' ', strip=True) if preview_el else ''

        comp_el = card.select_one('.job-card__company, .job-card__header p')
        company = comp_el.get_text(' ', strip=True) if comp_el else ''

        cards.append({
            'url': url,
            'title': title,
            'company': company,
            'preview': preview,
        })

    has_next = bool(soup.select_one('a[rel="next"], a[href*="page="]'))
    return cards, has_next


def parse_job_detail(html_doc: str, card: dict[str, str]) -> dict[str, Any]:
    """Complète une carte Relocate.me via Schema.org JobPosting JSON-LD."""
    jld = extract_job_posting_jsonld(html_doc)
    description = html_to_text(str(jld.get('description') or ''))
    if not description:
        description = card.get('preview', '')

    org = jld.get('hiringOrganization')
    company = (org.get('name', '') if isinstance(org, dict) else '') or card.get('company', '')
    location = format_location_from_jsonld(jld.get('jobLocation')) or 'Japan'
    salary = format_salary_from_jsonld(jld.get('baseSalary'))
    posted_at = str(jld.get('datePosted') or '')[:10]
    japanese_level = detect_japanese_requirement(description)

    return make_job(
        source='relocateme',
        url=card['url'],
        title=str(jld.get('title') or card.get('title') or ''),
        company=str(company),
        location=location,
        description=description[:4000],
        salary=salary,
        remote_policy='',
        visa_status='overseas_ok',
        japanese_level=japanese_level,
        tags=['Relocation & Visa'],
        posted_at=posted_at,
    )


def scrape(db: JobDatabase | None = None, max_pages: int = 5) -> list[dict[str, Any]]:
    """Récupère les offres Japon avec relocation/visa sur Relocate.me."""
    print('🌐 [Relocate.me] Récupération des offres...')
    session = create_session()
    all_cards: list[dict[str, str]] = []
    seen_urls: set[str] = set()

    for page in range(1, max_pages + 1):
        html_doc = fetch_text(session, SEARCH_URL.format(page=page))
        cards, has_next = parse_listing_html(html_doc)
        new_in_page = 0
        for c in cards:
            if c['url'] not in seen_urls:
                seen_urls.add(c['url'])
                all_cards.append(c)
                new_in_page += 1
        if new_in_page == 0 or not has_next:
            break
        time.sleep(0.4)

    results: list[dict[str, Any]] = []
    cache_updates: list[tuple[str, str, str]] = []

    for card in all_cards:
        url = card['url']
        if db and db.is_url_cached(url):
            continue
        if not is_relevant_title(card['title']) and not is_relevant_job(card['title'], card['preview']):
            cache_updates.append((url, 'relocateme', 'filtered_out'))
            continue

        try:
            detail_html = fetch_text(session, url)
            job = parse_job_detail(detail_html, card)
            time.sleep(0.3)
        except Exception as exc:
            print(f'  ⚠️ [Relocate.me] Erreur détail {url}: {exc}')
            cache_updates.append((url, 'relocateme', 'error'))
            continue

        if job['japanese_level'] == 'required':
            cache_updates.append((url, 'relocateme', 'japanese_required'))
            continue

        if not is_relevant_job(job['title'], job['description'], job['tags']):
            cache_updates.append((url, 'relocateme', 'filtered_out'))
            continue

        results.append(job)
        cache_updates.append((url, 'relocateme', 'matched'))

    if db and cache_updates:
        db.mark_urls_seen(cache_updates)

    print(f'✅ [Relocate.me] {len(results)} offre(s) candidate(s)')
    return results
