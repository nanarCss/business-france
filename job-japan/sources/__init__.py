# -*- coding: utf-8 -*-
"""Modèle normalisé des offres et registre des sources."""

from datetime import datetime
from typing import Any, Callable

from db import JobDatabase


def make_job(
    *,
    source: str,
    url: str,
    title: str,
    company: str = '',
    location: str = 'Japan',
    description: str = '',
    salary: str = '',
    remote_policy: str = '',
    visa_status: str = 'unknown',
    japanese_level: str = 'unknown',
    tags: list[str] | None = None,
    posted_at: str = '',
) -> dict[str, Any]:
    """Construit un dictionnaire d'offre normalisé entre toutes les sources."""
    return {
        'source': source,
        'url': url,
        'title': (title or '').strip(),
        'company': (company or '').strip(),
        'location': (location or 'Japan').strip(),
        'description': (description or '').strip(),
        'salary': (salary or '').strip(),
        'remote_policy': (remote_policy or '').strip(),
        'visa_status': visa_status,
        'japanese_level': japanese_level,
        'tags': [t for t in (tags or []) if t],
        'posted_at': (posted_at or '').strip(),
        'found_date': datetime.now().strftime('%Y-%m-%d'),
    }


def collect_from_sources(
    source_names: list[str] | tuple[str, ...],
    db: JobDatabase | None = None,
) -> list[dict[str, Any]]:
    """Exécute les scrapers demandés en isolant les pannes par source."""
    from sources.japandev import scrape as scrape_japandev
    from sources.linkedin import scrape as scrape_linkedin
    from sources.relocateme import scrape as scrape_relocateme
    from sources.tokyodev import scrape as scrape_tokyodev

    registry: dict[str, Callable[[JobDatabase | None], list[dict[str, Any]]]] = {
        'tokyodev': scrape_tokyodev,
        'japandev': scrape_japandev,
        'relocateme': scrape_relocateme,
        'linkedin': scrape_linkedin,
    }

    collected: list[dict[str, Any]] = []
    for name in source_names:
        scraper = registry.get(name)
        if scraper is None:
            print(f'⚠️ Source inconnue ignorée : {name}')
            continue
        try:
            jobs = scraper(db)
            collected.extend(jobs)
        except Exception as exc:
            print(f'⚠️ Source {name} en erreur (ignorée) : {exc}')
    return collected
