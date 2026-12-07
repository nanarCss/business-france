# -*- coding: utf-8 -*-
"""Tests unitaires pour le filtrage métier, la détection du japonais et SQLite."""

from config import detect_japanese_requirement, is_relevant_job, is_relevant_title
from db import JobDatabase
from main import deduplicate_candidates


def test_role_filtering_keeps_sysadmin_devops_and_rejects_noise():
    assert is_relevant_title('Senior DevOps Engineer') is True
    assert is_relevant_title('Linux System Administrator') is True
    assert is_relevant_title('Cloud Platform Engineer (K8S&NW Specialist)') is True
    assert is_relevant_title('Site Reliability Engineer (SRE)') is True
    assert is_relevant_title('Engineering Manager - DevOps') is True

    assert is_relevant_title('Product Manager II – Marketplace Data Platform') is False
    assert is_relevant_title('FullStack Engineer (Satellite Operation Planning)') is False
    assert is_relevant_title('Engineering Manager / EM - Platform') is False
    assert is_relevant_title('Frontend React Developer') is False
    assert is_relevant_title('English Teacher in Tokyo') is False


def test_generic_software_engineer_requires_strong_infra_signals():
    assert is_relevant_job('Software Engineer', 'Building web pages with React and CSS.') is False
    assert is_relevant_job(
        'Software Engineer',
        'Own Kubernetes clusters, Terraform IaC modules, and CI/CD pipelines on AWS.',
    ) is True
    assert is_relevant_job('Software Engineer', 'Backend work.', tags=['DevOps']) is True


def test_japanese_requirement_detection():
    assert detect_japanese_requirement('No Japanese required. English-only engineering team.') == 'none'
    assert detect_japanese_requirement('Japanese language skills are not required; Japanese is a plus.') == 'none'
    assert detect_japanese_requirement('Must have JLPT N2 and business-level Japanese required.') == 'required'
    assert detect_japanese_requirement('応募条件：日本語必須・ビジネスレベル') == 'required'
    assert detect_japanese_requirement('Join our cloud team in Tokyo building AWS platforms.') == 'unknown'


def test_database_cache_and_cross_source_dedup(tmp_path):
    db_file = str(tmp_path / 'test_jobs.db')
    db = JobDatabase(db_file)

    db.mark_urls_seen([
        ('https://example.com/ok', 'tokyodev', 'matched'),
        ('https://example.com/jp', 'tokyodev', 'japanese_required'),
        ('https://example.com/err', 'linkedin', 'error'),
    ])
    assert db.is_url_cached('https://example.com/ok') is True
    assert db.is_url_cached('https://example.com/jp') is True
    assert db.is_url_cached('https://example.com/err') is False
    assert db.is_url_cached('https://example.com/new') is False

    job = {
        'source': 'tokyodev',
        'url': 'https://www.tokyodev.com/companies/acme/jobs/sre',
        'title': 'Site Reliability Engineer',
        'company': 'Acme Corp',
        'location': 'Tokyo, Japan',
        'visa_status': 'overseas_ok',
        'japanese_level': 'none',
        'salary': '¥10M',
        'score_ia': 95,
        'raison_ia': 'SRE Linux/K8s',
        'found_date': '2026-12-07',
    }
    assert db.insert_job(job) is True
    assert db.insert_job(job) is False
    # Même offre sur un autre site (avec suffixe juridique) -> détectée via titre + entreprise normalisés
    assert db.job_exists('https://relocate.me/japan/tokyo/acme/sre-1', 'Site Reliability Engineer!', 'Acme Corporation') is True


def test_deduplicate_candidates_merges_richer_metadata(tmp_path):
    db = JobDatabase(str(tmp_path / 'merge.db'))
    jobs = [
        {
            'source': 'linkedin',
            'url': 'https://www.linkedin.com/jobs/view/123',
            'title': 'Cloud Platform Engineer',
            'company': 'PayPay',
            'visa_status': 'unknown',
            'japanese_level': 'unknown',
            'salary': '',
            'description': 'Short description',
        },
        {
            'source': 'japandev',
            'url': 'https://japan-dev.com/jobs/paypay/paypay-cloud-platform-engineer-1',
            'title': 'Cloud Platform Engineer',
            'company': 'PayPay',
            'visa_status': 'overseas_ok',
            'japanese_level': 'none',
            'salary': '¥9M - ¥13M',
            'description': 'Much longer detailed description with Kubernetes and AWS.',
        },
    ]
    deduped = deduplicate_candidates(jobs, db)
    assert len(deduped) == 1
    assert deduped[0]['visa_status'] == 'overseas_ok'
    assert deduped[0]['japanese_level'] == 'none'
    assert deduped[0]['salary'] == '¥9M - ¥13M'


def test_dry_run_read_only_db_does_not_write(tmp_path):
    db_file = str(tmp_path / 'readonly.db')
    ro_db = JobDatabase(db_file, read_only=True)
    ro_db.mark_urls_seen([('https://example.com/1', 'tokyodev', 'matched')])
    assert ro_db.is_url_cached('https://example.com/1') is False
    assert ro_db.insert_job({'url': 'https://example.com/1', 'title': 'DevOps', 'company': 'X'}) is True
    assert not (tmp_path / 'readonly.db').exists()
