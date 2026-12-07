# -*- coding: utf-8 -*-
"""Tests unitaires hors-ligne des parseurs HTML, JSON-LD et Nuxt."""

import json

from sources.http_client import format_salary_range, normalize_url
from sources.japandev import decode_nuxt_value, parse_listing_nuxt
from sources.linkedin import parse_detail_html as parse_li_detail
from sources.linkedin import parse_search_cards as parse_li_cards
from sources.relocateme import parse_job_detail as parse_rel_detail
from sources.relocateme import parse_listing_html as parse_rel_listing
from sources.tokyodev import parse_job_detail as parse_td_detail
from sources.tokyodev import parse_listing_html as parse_td_listing


def test_url_normalization_and_salary_formatting():
    assert normalize_url('https://Example.com/jobs/123/?utm_source=x&ref=abc&page=2#top') == (
        'https://example.com/jobs/123?page=2'
    )
    assert format_salary_range(8_000_000, 12_500_000, 'JPY') == '¥8M - ¥12.5M'


def test_tokyodev_listing_and_detail_parser():
    listing_html = """
    <div class="company-block">
      <h2><a href="/companies/acme">Acme Cloud</a></h2>
      <div class="relative mt-4">
        <div class="relative first:mt-0 mt-4">
          <a href="/companies/acme/jobs/senior-sre">Senior SRE</a>
          <a class="text-sm tag" href="/jobs/no-japanese-required">No Japanese required</a>
          <a class="text-sm tag" href="/jobs/apply-from-abroad">Apply from abroad</a>
          <a class="text-sm tag" href="/jobs/fully-remote">Fully remote</a>
          <a class="text-sm tag" href="/jobs/devops">DevOps<span class="sr-only"> jobs</span></a>
        </div>
      </div>
    </div>
    """
    cards = parse_td_listing(listing_html)
    assert len(cards) == 1
    assert cards[0]['company'] == 'Acme Cloud'
    assert cards[0]['japanese_level'] == 'none'
    assert cards[0]['visa_status'] == 'overseas_ok'
    assert cards[0]['remote_policy'] == 'Fully remote'

    jld = {
        '@context': 'https://schema.org/',
        '@type': 'JobPosting',
        'title': 'Senior SRE',
        'description': '<p>Manage Kubernetes on AWS and Linux infrastructure.</p>',
        'datePosted': '2026-12-01',
        'hiringOrganization': {'@type': 'Organization', 'name': 'Acme Cloud'},
        'jobLocation': {'@type': 'Place', 'address': {'addressLocality': 'Tokyo', 'addressCountry': 'JP'}},
        'baseSalary': {'currency': 'JPY', 'value': {'minValue': 9000000, 'maxValue': 13000000}},
    }
    detail_html = f'<script type="application/ld+json">{json.dumps(jld)}</script>'
    job = parse_td_detail(detail_html, cards[0])
    assert job['salary'] == '¥9M - ¥13M'
    assert job['location'] == 'Tokyo, JP'
    assert 'Kubernetes on AWS' in job['description']


def test_japandev_nuxt_decoder_and_listing():
    nuxt_arr = [
        {'algolia-state-jobs:/jobs': 1},
        {'Job_production': 2},
        {'results': 3},
        [4],
        {'hits': 5},
        [6],
        {
            'title': 7,
            'slug': 8,
            'company': 9,
            'company_name': 10,
            'location': 11,
            'japanese_level_enum': 12,
            'candidate_location': 13,
            'sponsors_visas': 14,
            'remote_level': 15,
            'salary_min': 16,
            'salary_max': 17,
            'skill_names': 18,
            'intro': 19,
        },
        'Platform Engineer (AWS / Linux)',
        'acme-platform-engineer-1',
        {'slug': 20, 'name': 10},
        'Acme JP',
        'Tokyo',
        'japanese_level_not_required',
        'candidate_location_anywhere',
        'sponsors_visas_yes',
        'remote_level_full_japan',
        8000000,
        11000000,
        ['Set', [21, 22]],
        '<p>Terraform and Kubernetes</p>',
        'acme-jp',
        'AWS',
        'Linux',
    ]
    decoded = decode_nuxt_value(nuxt_arr, 0)
    assert decoded['algolia-state-jobs:/jobs']['Job_production']['results'][0]['hits'][0]['skill_names'] == ['AWS', 'Linux']

    html_doc = f'<script id="__NUXT_DATA__">{json.dumps(nuxt_arr)}</script>'
    jobs = parse_listing_nuxt(html_doc)
    assert len(jobs) == 1
    assert jobs[0]['url'] == 'https://japan-dev.com/jobs/acme-jp/acme-platform-engineer-1'
    assert jobs[0]['visa_status'] == 'overseas_ok'
    assert jobs[0]['japanese_level'] == 'none'
    assert jobs[0]['salary'] == '¥8M - ¥11M'


def test_relocateme_and_linkedin_parsers():
    rel_html = """
    <div class="job-card">
      <div class="job-card__header"><p class="job-card__company">HENNGE</p></div>
      <div class="job-card__title">
        <a href="/japan/tokyo/hennge/infra-101"><b>Infrastructure Engineer</b> in Tokyo</a>
      </div>
      <p class="job-card__preview">Linux and AWS cloud infra.</p>
    </div>
    <a href="?country=Japan&page=2" rel="next">Next</a>
    """
    cards, has_next = parse_rel_listing(rel_html)
    assert has_next is True
    assert len(cards) == 1
    assert cards[0]['title'] == 'Infrastructure Engineer'
    assert cards[0]['company'] == 'HENNGE'

    rel_jld = {
        '@type': 'JobPosting',
        'title': 'Infrastructure Engineer',
        'description': '<p>No Japanese required. Full visa support.</p>',
        'hiringOrganization': {'name': 'HENNGE'},
        'jobLocation': {'address': {'addressLocality': 'Tokyo', 'addressCountry': 'Japan'}},
    }
    rel_job = parse_rel_detail(f'<script type="application/ld+json">{json.dumps(rel_jld)}</script>', cards[0])
    assert rel_job['visa_status'] == 'overseas_ok'
    assert rel_job['japanese_level'] == 'none'

    li_search = """
    <li>
      <div class="base-card" data-entity-urn="urn:li:jobPosting:99887766">
        <a class="base-card__full-link" href="https://jp.linkedin.com/jobs/view/devops-99887766"></a>
        <h3 class="base-search-card__title">Senior DevOps Engineer</h3>
        <h4 class="base-search-card__subtitle">Mercari</h4>
        <span class="job-search-card__location">Tokyo, Japan</span>
        <time datetime="2026-12-06">1 day ago</time>
      </div>
    </li>
    """
    li_cards = parse_li_cards(li_search)
    assert len(li_cards) == 1
    assert li_cards[0]['job_id'] == '99887766'

    li_detail = """
    <div class="show-more-less-html__markup">
      Build Kubernetes &amp; Terraform CI/CD. Visa sponsorship provided. No Japanese required.
    </div>
    """
    li_job = parse_li_detail(li_detail, li_cards[0])
    assert li_job['visa_status'] == 'overseas_ok'
    assert li_job['japanese_level'] == 'none'
