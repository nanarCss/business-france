#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Orchestrateur CLI pour job-japan : collecte, déduplication, analyse IA et digest email."""

import argparse
import os
from typing import Any

from ai_analyzer import analyze_and_filter_jobs
from config import ALLOW_BASIC_JAPANESE, DB_FILE, ENABLED_SOURCES_DEFAULT, OVERSEAS_ONLY, env_str
from db import JobDatabase, build_dedup_key
from notifier import render_digest_html, send_email_digest
from sources import collect_from_sources


def _merge_richer_job(existing: dict[str, Any], candidate: dict[str, Any]) -> dict[str, Any]:
    """Fusionne deux doublons inter-sites en conservant les métadonnées les plus complètes."""
    merged = dict(existing)
    if merged.get('visa_status', 'unknown') == 'unknown' and candidate.get('visa_status', 'unknown') != 'unknown':
        merged['visa_status'] = candidate['visa_status']
    if merged.get('japanese_level', 'unknown') == 'unknown' and candidate.get('japanese_level', 'unknown') != 'unknown':
        merged['japanese_level'] = candidate['japanese_level']
    if not merged.get('salary') and candidate.get('salary'):
        merged['salary'] = candidate['salary']
    if len(candidate.get('description', '')) > len(merged.get('description', '')):
        merged['description'] = candidate['description']
    return merged


def deduplicate_candidates(
    jobs: list[dict[str, Any]],
    db: JobDatabase,
) -> list[dict[str, Any]]:
    """Déduplique les offres au sein du batch et face à la base SQLite."""
    by_key: dict[str, dict[str, Any]] = {}
    seen_urls: set[str] = set()

    for job in jobs:
        url = job.get('url', '')
        title = job.get('title', '')
        company = job.get('company', '')
        if not url or not title:
            continue
        if db.job_exists(url, title, company):
            continue

        dedup_key = build_dedup_key(title, company)
        if dedup_key in by_key:
            by_key[dedup_key] = _merge_richer_job(by_key[dedup_key], job)
            continue
        if url in seen_urls:
            continue
        seen_urls.add(url)
        by_key[dedup_key] = job

    return list(by_key.values())


def parse_args(argv: list[str] | None = None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        description='Scraper multi-sources SysAdmin / DevOps au Japon (sans japonais requis).'
    )
    default_sources = env_str('ENABLED_SOURCES', ','.join(ENABLED_SOURCES_DEFAULT))
    parser.add_argument(
        '--sources',
        default=default_sources,
        help='Sources séparées par virgules (tokyodev,japandev,relocateme,linkedin)',
    )
    parser.add_argument(
        '--overseas-only',
        action='store_true',
        default=OVERSEAS_ONLY,
        help="Ne garder que les offres avec visa/sponsoring depuis l'étranger",
    )
    parser.add_argument(
        '--allow-basic-japanese',
        action='store_true',
        default=ALLOW_BASIC_JAPANESE,
        help='Inclure aussi les offres demandant un japonais basique/conversationnel',
    )
    parser.add_argument(
        '--no-ai',
        action='store_true',
        help='Désactiver Gemini et utiliser uniquement le tri heuristique',
    )
    parser.add_argument(
        '--no-email',
        action='store_true',
        help="Ne pas envoyer d'email SMTP",
    )
    parser.add_argument(
        '--dry-run',
        action='store_true',
        help="Exécuter sans écrire en base ni envoyer d'email",
    )
    parser.add_argument(
        '--ignore-cache',
        action='store_true',
        help='Ignorer le cache seen_urls lors du scraping',
    )
    parser.add_argument(
        '--export-html',
        default='',
        help='Chemin optionnel pour sauvegarder un aperçu HTML du digest',
    )
    return parser.parse_args(argv)


def main(argv: list[str] | None = None) -> int:
    args = parse_args(argv)
    sources = [s.strip().lower() for s in args.sources.split(',') if s.strip()]

    print('\n' + '=' * 60)
    print('🇯🇵 JOB-JAPAN — SysAdmin / DevOps / SRE Scraper')
    print(f"📡 Sources : {', '.join(sources)}")
    print('=' * 60 + '\n')

    db = JobDatabase(DB_FILE, read_only=args.dry_run)
    if not args.dry_run:
        print(f'📊 Base AVANT : {db.count_jobs()} offre(s), {db.count_seen_urls()} URL(s) en cache\n')

    scrape_db = None if args.ignore_cache else db
    raw_jobs = collect_from_sources(sources, db=scrape_db)
    print(f'\n📥 Total brut collecté : {len(raw_jobs)} offre(s)')

    new_candidates = deduplicate_candidates(raw_jobs, db)
    print(f'🆕 Nouvelles offres uniques à analyser : {len(new_candidates)}\n')

    final_jobs = analyze_and_filter_jobs(
        new_candidates,
        use_ai=not args.no_ai,
        overseas_only=args.overseas_only,
        allow_basic_japanese=args.allow_basic_japanese,
    )

    if not args.dry_run:
        inserted = sum(1 for job in final_jobs if db.insert_job(job))
        print(f'💾 {inserted} nouvelle(s) offre(s) enregistrée(s) en base')
    else:
        print(f'🧪 [dry-run] {len(final_jobs)} offre(s) retenue(s) (non persistées)')

    if args.export_html and final_jobs:
        out_path = os.path.abspath(args.export_html)
        with open(out_path, 'w', encoding='utf-8') as fh:
            fh.write(render_digest_html(final_jobs))
        print(f'📝 Aperçu HTML généré : {out_path}')

    if final_jobs and args.dry_run:
        print('\n📋 Top aperçu :')
        for i, job in enumerate(final_jobs[:15], 1):
            print(
                f"  {i:2d}. [{job.get('score_ia', 0):3d}/100] [{job.get('source')}] "
                f"{job.get('title')} @ {job.get('company')} "
                f"(visa={job.get('visa_status')}, jp={job.get('japanese_level')})"
            )

    if not args.dry_run and not args.no_email:
        send_email_digest(final_jobs)

    if not args.dry_run:
        print(f'\n📊 Base APRÈS : {db.count_jobs()} offre(s), {db.count_seen_urls()} URL(s) en cache')
    print('\n✅ Terminé !\n')
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
