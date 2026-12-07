# -*- coding: utf-8 -*-
"""Persistance SQLite : cache des URLs inspectées et déduplication des offres."""

import os
import re
import sqlite3
from typing import Iterable

COMPANY_SUFFIX_RE = re.compile(
    r'\b(?:corporation|corp|incorporated|inc|limited|ltd|llc|co|kk|k\.k\.|gmbh)\b',
    re.IGNORECASE,
)


def normalize_token(value: str) -> str:
    """Normalise un titre ou nom d'entreprise pour la déduplication inter-sites."""
    cleaned = re.sub(r'[^a-z0-9]+', ' ', (value or '').lower()).strip()
    return re.sub(r'\s+', ' ', cleaned)


def normalize_company(value: str) -> str:
    """Normalise un nom d'entreprise en retirant les suffixes juridiques courants."""
    without_suffix = COMPANY_SUFFIX_RE.sub(' ', value or '')
    return normalize_token(without_suffix) or normalize_token(value)


def build_dedup_key(title: str, company: str) -> str:
    """Construit une clé composite normalisée (titre + entreprise)."""
    return f"{normalize_token(title)}::{normalize_company(company)}"


class JobDatabase:
    """Gère le cache des URLs analysées et l'historique des offres retenues."""

    def __init__(self, db_path: str, read_only: bool = False):
        self.db_path = db_path
        self.read_only = read_only
        if not read_only:
            self._init_schema()

    def _connect(self) -> sqlite3.Connection:
        if self.read_only:
            abs_path = os.path.abspath(self.db_path)
            return sqlite3.connect(f'file:{abs_path}?mode=ro', uri=True)
        return sqlite3.connect(self.db_path)

    def _can_read(self) -> bool:
        return not self.read_only or os.path.exists(self.db_path)

    def _init_schema(self) -> None:
        with self._connect() as conn:
            conn.execute(
                '''
                CREATE TABLE IF NOT EXISTS seen_urls (
                    url TEXT PRIMARY KEY,
                    source TEXT NOT NULL,
                    status TEXT NOT NULL,
                    first_seen TIMESTAMP DEFAULT CURRENT_TIMESTAMP
                )
                '''
            )
            conn.execute(
                '''
                CREATE TABLE IF NOT EXISTS jobs (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    dedup_key TEXT NOT NULL UNIQUE,
                    url TEXT NOT NULL UNIQUE,
                    source TEXT NOT NULL,
                    title TEXT NOT NULL,
                    company TEXT,
                    location TEXT,
                    visa_status TEXT,
                    japanese_level TEXT,
                    salary TEXT,
                    score_ia INTEGER DEFAULT 0,
                    raison_ia TEXT,
                    date_found TEXT,
                    created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
                )
                '''
            )
            conn.commit()

    def is_url_cached(self, url: str) -> bool:
        """Retourne True si l'URL a déjà été traitée sans erreur transitoire."""
        if not self._can_read():
            return False
        try:
            with self._connect() as conn:
                row = conn.execute(
                    'SELECT status FROM seen_urls WHERE url = ?',
                    (url,),
                ).fetchone()
        except sqlite3.OperationalError:
            return False
        return row is not None and row[0] != 'error'

    def mark_urls_seen(self, entries: Iterable[tuple[str, str, str]]) -> None:
        """Enregistre en lot des tuples (url, source, status) dans seen_urls."""
        if self.read_only:
            return
        items = list(entries)
        if not items:
            return
        with self._connect() as conn:
            conn.executemany(
                '''
                INSERT INTO seen_urls (url, source, status)
                VALUES (?, ?, ?)
                ON CONFLICT(url) DO UPDATE SET status = excluded.status
                ''',
                items,
            )
            conn.commit()

    def job_exists(self, url: str, title: str, company: str) -> bool:
        """Vérifie si une offre existe déjà par URL ou par couple (titre, entreprise)."""
        if not self._can_read():
            return False
        dedup_key = build_dedup_key(title, company)
        try:
            with self._connect() as conn:
                row = conn.execute(
                    'SELECT 1 FROM jobs WHERE url = ? OR dedup_key = ? LIMIT 1',
                    (url, dedup_key),
                ).fetchone()
            return row is not None
        except sqlite3.OperationalError:
            return False

    def insert_job(self, job: dict) -> bool:
        """Insère une offre retenue; retourne False si doublon."""
        if self.read_only:
            return True
        dedup_key = build_dedup_key(job.get('title', ''), job.get('company', ''))
        try:
            with self._connect() as conn:
                conn.execute(
                    '''
                    INSERT INTO jobs (
                        dedup_key, url, source, title, company, location,
                        visa_status, japanese_level, salary, score_ia, raison_ia, date_found
                    )
                    VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                    ''',
                    (
                        dedup_key,
                        job.get('url', ''),
                        job.get('source', ''),
                        job.get('title', ''),
                        job.get('company', ''),
                        job.get('location', ''),
                        job.get('visa_status', 'unknown'),
                        job.get('japanese_level', 'unknown'),
                        job.get('salary', ''),
                        int(job.get('score_ia', 0) or 0),
                        job.get('raison_ia', ''),
                        job.get('found_date', ''),
                    ),
                )
                conn.commit()
            return True
        except sqlite3.IntegrityError:
            return False

    def count_jobs(self) -> int:
        if not self._can_read():
            return 0
        with self._connect() as conn:
            row = conn.execute('SELECT COUNT(*) FROM jobs').fetchone()
        return int(row[0]) if row else 0

    def count_seen_urls(self) -> int:
        if not self._can_read():
            return 0
        with self._connect() as conn:
            row = conn.execute('SELECT COUNT(*) FROM seen_urls').fetchone()
        return int(row[0]) if row else 0

    def recent_jobs(self, limit: int = 5) -> list[tuple]:
        if not self._can_read():
            return []
        with self._connect() as conn:
            return conn.execute(
                'SELECT source, title, company, visa_status, score_ia FROM jobs ORDER BY id DESC LIMIT ?',
                (limit,),
            ).fetchall()
