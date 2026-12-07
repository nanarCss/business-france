# -*- coding: utf-8 -*-
"""Tests unitaires pour l'analyseur Gemini, les filtres post-IA et le rendu email."""

import json

import ai_analyzer
from notifier import render_digest_html


def test_extract_analysis_json_handles_markdown_and_clamps_scores():
    raw = """```json
    {"resultats": [
      {"id": 0, "score": 140, "visa_support": "overseas_ok", "japanese_level": "none", "stack": "AWS, K8s", "raison": "Top match"}
    ]}
    ```"""
    parsed = ai_analyzer._extract_analysis_json(raw)
    assert parsed[0]['score'] == 100
    assert parsed[0]['visa_support'] == 'overseas_ok'
    assert parsed[0]['japanese_level'] == 'none'


def test_analyze_and_filter_jobs_with_mocked_gemini(monkeypatch):
    monkeypatch.setenv('GEMINI_API_KEY', 'fake-key')

    class DummyClient:
        def __init__(self, api_key):
            self.api_key = api_key

    monkeypatch.setattr(ai_analyzer.genai, 'Client', DummyClient)

    def fake_analyze_batch(client, model_candidates, batch):
        return {
            0: {
                'score': 94,
                'visa_support': 'japan_only',  # ne doit PAS écraser 'overseas_ok' connu de la source
                'japanese_level': 'none',
                'stack': 'AWS, Terraform, Kubernetes',
                'raison': 'Parfait match DevOps anglophone',
            },
            1: {
                'score': 80,
                'visa_support': 'overseas_ok',
                'japanese_level': 'required',  # doit être exclu post-IA
                'stack': 'Linux, Ansible',
                'raison': 'Requiert japonais business',
            },
        }

    monkeypatch.setattr(ai_analyzer, '_analyze_batch', fake_analyze_batch)

    jobs = [
        {
            'source': 'tokyodev',
            'url': 'https://www.tokyodev.com/companies/a/jobs/devops',
            'title': 'DevOps Engineer',
            'company': 'Alpha',
            'location': 'Tokyo',
            'description': 'AWS Terraform Kubernetes',
            'visa_status': 'overseas_ok',
            'japanese_level': 'none',
            'tags': ['DevOps'],
        },
        {
            'source': 'linkedin',
            'url': 'https://www.linkedin.com/jobs/view/2',
            'title': 'Linux SysAdmin',
            'company': 'Beta',
            'location': 'Tokyo',
            'description': 'Must speak fluent Japanese daily.',
            'visa_status': 'unknown',
            'japanese_level': 'unknown',
            'tags': [],
        },
    ]

    result = ai_analyzer.analyze_and_filter_jobs(jobs, use_ai=True, overseas_only=True)
    assert len(result) == 1
    assert result[0]['title'] == 'DevOps Engineer'
    assert result[0]['visa_status'] == 'overseas_ok'
    assert result[0]['score_ia'] == 94


def test_heuristic_fallback_without_api_key(monkeypatch):
    monkeypatch.delenv('GEMINI_API_KEY', raising=False)
    jobs = [
        {
            'source': 'relocateme',
            'url': 'https://relocate.me/japan/tokyo/x/1',
            'title': 'Site Reliability Engineer',
            'company': 'X',
            'location': 'Tokyo',
            'description': 'Linux Kubernetes Terraform Prometheus',
            'visa_status': 'overseas_ok',
            'japanese_level': 'none',
            'tags': [],
        },
        {
            'source': 'tokyodev',
            'url': 'https://tokyodev.com/companies/y/jobs/2',
            'title': 'Platform Engineer',
            'company': 'Y',
            'location': 'Tokyo',
            'description': 'AWS Docker',
            'visa_status': 'japan_only',
            'japanese_level': 'none',
            'tags': [],
        },
    ]
    all_kept = ai_analyzer.analyze_and_filter_jobs(jobs, use_ai=True, overseas_only=False)
    assert len(all_kept) == 2
    assert all_kept[0]['title'] == 'Site Reliability Engineer'

    overseas = ai_analyzer.analyze_and_filter_jobs(jobs, use_ai=True, overseas_only=True)
    assert len(overseas) == 1
    assert overseas[0]['visa_status'] == 'overseas_ok'


def test_render_digest_html_escapes_and_shows_badges():
    html_out = render_digest_html([
        {
            'source': 'tokyodev',
            'url': 'https://www.tokyodev.com/companies/acme/jobs/sre',
            'title': 'Senior <SRE> & DevOps',
            'company': 'Acme',
            'location': 'Tokyo',
            'visa_status': 'overseas_ok',
            'japanese_level': 'none',
            'salary': '¥9M - ¥13M',
            'remote_policy': 'Fully remote',
            'stack_ia': 'Kubernetes, AWS, Linux',
            'score_ia': 92,
            'raison_ia': 'Excellent match infra',
            'description': 'Run <script>alert(1)</script> safely.',
        }
    ])
    assert '<script>alert(1)</script>' not in html_out
    assert '&lt;script&gt;alert(1)&lt;/script&gt;' in html_out
    assert '🛂 Visa / Overseas OK' in html_out
    assert '🗣️ Japonais : Non requis' in html_out
    assert '¥9M - ¥13M' in html_out
    assert '🤖 92/100' in html_out
