# -*- coding: utf-8 -*-
"""Scraper Japan Dev (https://japan-dev.com) via __NUXT_DATA__ et sitemap XML."""

import json
import re
import time
from concurrent.futures import ThreadPoolExecutor, as_completed
from typing import Any

from config import (
    ALLOW_BASIC_JAPANESE,
    is_relevant_job,
    is_relevant_title,
)
from db import JobDatabase
from sources import make_job
from sources.http_client import (
    create_session,
    extract_job_posting_jsonld,
    fetch_text,
    format_salary_range,
    html_to_text,
    normalize_url,
)

JOBS_URL = 'https://japan-dev.com/jobs'
SITEMAP_URL = 'https://japan-dev.com/cdn/sitemaps/sitemap.xml'

NUXT_WRAPPER_TAGS = frozenset({'ShallowReactive', 'Reactive', 'Ref', 'EmptyRef', 'ShallowRef'})
REMOTE_LABELS = {
    'remote_level_full_japan': 'Fully remote (Japan)',
    'remote_level_partial': 'Hybrid / Partially remote',
    'remote_level_around_office': 'Around office / Hybrid',
    'remote_level_none': 'On-site',
}


def decode_nuxt_value(arr: list[Any], idx: int, depth: int = 0) -> Any:
    """Résout récursivement les références d'index du payload Nuxt 3 (__NUXT_DATA__)."""
    if depth > 25 or idx < 0 or idx >= len(arr):
        return None
    val = arr[idx]
    if isinstance(val, list):
        if len(val) == 2 and isinstance(val[0], str) and val[0] in NUXT_WRAPPER_TAGS:
            return decode_nuxt_value(arr, val[1], depth + 1) if isinstance(val[1], int) else val[1]
        if len(val) == 2 and val[0] == 'Set' and isinstance(val[1], list):
            return [
                decode_nuxt_value(arr, item, depth + 1) if isinstance(item, int) else item
                for item in val[1]
            ]
        return [
            decode_nuxt_value(arr, item, depth + 1) if isinstance(item, int) else item
            for item in val
        ]
    if isinstance(val, dict):
        return {
            k: (decode_nuxt_value(arr, v, depth + 1) if isinstance(v, int) else v)
            for k, v in val.items()
        }
    return val


def _extract_nuxt_array(html_doc: str) -> list[Any] | None:
    match = re.search(r'<script[^>]*id="__NUXT_DATA__"[^>]*>(.*?)</script>', html_doc or '', re.S)
    if not match:
        return None
    try:
        parsed = json.loads(match.group(1))
        return parsed if isinstance(parsed, list) else None
    except json.JSONDecodeError:
        return None


def _map_japanese_level(enum_val: str | None) -> str:
    mapping = {
        'japanese_level_not_required': 'none',
        'japanese_level_conversational': 'basic',
        'japanese_level_business_level': 'required',
        'japanese_level_fluent': 'required',
    }
    return mapping.get(str(enum_val or ''), 'unknown')


def _map_visa_status(sponsors_visas: str | None, candidate_location: str | None) -> str:
    visas = str(sponsors_visas or '')
    cand = str(candidate_location or '')
    if visas == 'sponsors_visas_yes' or cand == 'candidate_location_anywhere':
        return 'overseas_ok'
    if visas == 'sponsors_visas_no':
        return 'no_visa'
    if cand == 'candidate_location_japan_only':
        return 'japan_only'
    return 'unknown'


def _job_from_record(record: dict[str, Any], url: str, jld: dict[str, Any] | None = None) -> dict[str, Any]:
    company_obj = record.get('company')
    company_name = (
        record.get('company_name')
        or (company_obj.get('name') if isinstance(company_obj, dict) else '')
        or ''
    )
    if not company_name and isinstance(jld, dict):
        org = jld.get('hiringOrganization')
        if isinstance(org, dict):
            company_name = str(org.get('name') or '')

    skill_names = record.get('skill_names') or record.get('skills') or []
    tags = [str(s) for s in skill_names if isinstance(s, str) and s.lower() != 'engineering']

    raw_desc_parts = [
        record.get('intro') or '',
        record.get('requirements') or '',
        record.get('details') or '',
        record.get('technologies') or '',
    ]
    description = html_to_text('\n'.join(str(p) for p in raw_desc_parts if p))
    if not description and isinstance(jld, dict):
        description = html_to_text(str(jld.get('description') or ''))

    salary = format_salary_range(record.get('salary_min'), record.get('salary_max'), 'JPY')
    posted_at = str(record.get('published_at') or record.get('job_post_date') or '')[:10]
    if not posted_at and isinstance(jld, dict):
        posted_at = str(jld.get('datePosted') or '')[:10]

    return make_job(
        source='japandev',
        url=normalize_url(url),
        title=str(record.get('title') or (jld or {}).get('title') or ''),
        company=str(company_name),
        location=str(record.get('location') or 'Japan'),
        description=description[:4000],
        salary=salary,
        remote_policy=REMOTE_LABELS.get(str(record.get('remote_level') or ''), ''),
        visa_status=_map_visa_status(record.get('sponsors_visas'), record.get('candidate_location')),
        japanese_level=_map_japanese_level(record.get('japanese_level_enum')),
        tags=tags[:10],
        posted_at=posted_at,
    )


def parse_listing_nuxt(html_doc: str) -> list[dict[str, Any]]:
    """Extrait la liste des offres pré-hydratées depuis https://japan-dev.com/jobs."""
    arr = _extract_nuxt_array(html_doc)
    if not arr:
        return []

    hits: list[dict[str, Any]] = []
    for item in arr:
        if isinstance(item, dict) and 'algolia-state-jobs:/jobs' in item:
            state = decode_nuxt_value(arr, item['algolia-state-jobs:/jobs'])
            results = (state or {}).get('Job_production', {}).get('results', [])
            if results and isinstance(results[0], dict):
                hits = results[0].get('hits') or []
            break

    jobs: list[dict[str, Any]] = []
    for hit in hits:
        if not isinstance(hit, dict):
            continue
        slug = hit.get('slug') or ''
        company_obj = hit.get('company') or {}
        comp_slug = company_obj.get('slug') if isinstance(company_obj, dict) else ''
        if not slug or not comp_slug:
            continue
        url = f'https://japan-dev.com/jobs/{comp_slug}/{slug}'
        jobs.append(_job_from_record(hit, url))
    return jobs


def parse_job_detail_html(html_doc: str, url: str) -> dict[str, Any] | None:
    """Extrait une fiche complète Japan Dev depuis son __NUXT_DATA__ et JSON-LD."""
    arr = _extract_nuxt_array(html_doc)
    jld = extract_job_posting_jsonld(html_doc)
    if arr:
        for idx, item in enumerate(arr):
            if isinstance(item, dict) and 'japanese_level_enum' in item and 'title' in item:
                record = decode_nuxt_value(arr, idx)
                if isinstance(record, dict):
                    return _job_from_record(record, url, jld=jld)
    if jld:
        return _job_from_record({}, url, jld=jld)
    return None


def _slug_looks_relevant(url: str) -> bool:
    slug = url.rstrip('/').rsplit('/', 1)[-1].replace('-', ' ')
    return is_relevant_title(slug)


def _passes_filters(job: dict[str, Any]) -> tuple[bool, str]:
    jp = job.get('japanese_level', 'unknown')
    if jp == 'required' or (jp == 'basic' and not ALLOW_BASIC_JAPANESE):
        return False, 'japanese_required'
    if not is_relevant_job(job.get('title', ''), job.get('description', ''), job.get('tags', [])):
        return False, 'filtered_out'
    return True, 'matched'


def scrape(db: JobDatabase | None = None) -> list[dict[str, Any]]:
    """Récupère les offres DevOps/SysAdmin sans japonais sur Japan Dev."""
    print('🌐 [Japan Dev] Récupération des offres...')
    session = create_session()

    results: list[dict[str, Any]] = []
    seen_in_run: set[str] = set()
    cache_updates: list[tuple[str, str, str]] = []

    # 1. Offres récentes pré-hydratées sur /jobs (60 offres, 1 seule requête)
    listing_html = fetch_text(session, JOBS_URL)
    for job in parse_listing_nuxt(listing_html):
        url = job['url']
        seen_in_run.add(url)
        if db and db.is_url_cached(url):
            continue
        ok, status = _passes_filters(job)
        cache_updates.append((url, 'japandev', status))
        if ok:
            results.append(job)

    # 2. Compléter avec les URLs pertinentes du sitemap non encore en cache
    try:
        sitemap_xml = fetch_text(session, SITEMAP_URL)
        all_urls = [
            normalize_url(u)
            for u in re.findall(r'<loc>(https://japan-dev\.com/jobs/[^<]+)</loc>', sitemap_xml)
        ]
    except Exception as exc:
        print(f'  ⚠️ [Japan Dev] Sitemap indisponible ({exc})')
        all_urls = []

    to_fetch: list[str] = []
    for url in all_urls:
        if url in seen_in_run or (db and db.is_url_cached(url)):
            continue
        if not _slug_looks_relevant(url):
            cache_updates.append((url, 'japandev', 'filtered_out'))
            continue
        to_fetch.append(url)

    def _fetch_detail(target_url: str) -> tuple[str, dict[str, Any] | None, str | None]:
        local_session = create_session()
        try:
            detail_html = fetch_text(local_session, target_url)
            time.sleep(0.15)
            return target_url, parse_job_detail_html(detail_html, target_url), None
        except Exception as exc:
            return target_url, None, str(exc)

    if to_fetch:
        print(f'  🔎 [Japan Dev] Inspection de {len(to_fetch)} fiche(s) ciblée(s) du sitemap...')
        with ThreadPoolExecutor(max_workers=4) as pool:
            futures = [pool.submit(_fetch_detail, u) for u in to_fetch]
            for fut in as_completed(futures):
                url, job, err = fut.result()
                if err or job is None:
                    cache_updates.append((url, 'japandev', 'error'))
                    continue
                ok, status = _passes_filters(job)
                cache_updates.append((url, 'japandev', status))
                if ok:
                    results.append(job)

    if db and cache_updates:
        db.mark_urls_seen(cache_updates)

    print(f'✅ [Japan Dev] {len(results)} offre(s) candidate(s)')
    return results
