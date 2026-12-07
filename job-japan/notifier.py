# -*- coding: utf-8 -*-
"""Génération du digest email HTML et envoi SMTP."""

import html
import smtplib
from datetime import datetime
from email.mime.multipart import MIMEMultipart
from email.mime.text import MIMEText
from email.utils import formataddr
from typing import Any

from config import EMAIL_CONFIG

SOURCE_LABELS = {
    'tokyodev': ('TokyoDev', '#e0e7ff', '#3730a3'),
    'japandev': ('Japan Dev', '#fae8ff', '#86198f'),
    'relocateme': ('Relocate.me', '#ccfbf1', '#115e59'),
    'linkedin': ('LinkedIn', '#dbeafe', '#1e40af'),
}

VISA_BADGES = {
    'overseas_ok': ('🛂 Visa / Overseas OK', '#dcfce7', '#166534'),
    'japan_only': ('🇯🇵 Résidents Japon', '#fef9c3', '#854d0e'),
    'no_visa': ('⛔ Pas de sponsoring visa', '#fee2e2', '#991b1b'),
    'unknown': ('🛂 Visa non précisé', '#f1f5f9', '#475569'),
}

JAPANESE_BADGES = {
    'none': ('🗣️ Japonais : Non requis', '#dcfce7', '#166534'),
    'basic': ('🗣️ Japonais : Basique / Optionnel', '#fef9c3', '#854d0e'),
    'required': ('🗣️ Japonais requis', '#fee2e2', '#991b1b'),
    'unknown': ('🗣️ Langue non précisée', '#f1f5f9', '#475569'),
}


def _pill(text: str, bg: str, color: str) -> str:
    return (
        f'<span style="display:inline-block;background:{bg};color:{color};'
        f'padding:4px 10px;border-radius:12px;font-size:11px;font-weight:700;'
        f'margin-right:6px;margin-bottom:6px;">{html.escape(text)}</span>'
    )


def _format_job_card(job: dict[str, Any], index: int) -> str:
    title = html.escape(job.get('title', ''))
    company = html.escape(job.get('company', '') or 'Entreprise non précisée')
    location = html.escape(job.get('location', '') or 'Japan')

    src_key = job.get('source', '')
    src_label, src_bg, src_color = SOURCE_LABELS.get(src_key, (src_key.upper() or 'JOB', '#e2e8f0', '#334155'))
    visa_label, visa_bg, visa_color = VISA_BADGES.get(job.get('visa_status', 'unknown'), VISA_BADGES['unknown'])
    jp_label, jp_bg, jp_color = JAPANESE_BADGES.get(job.get('japanese_level', 'unknown'), JAPANESE_BADGES['unknown'])

    badges_html = (
        _pill(visa_label, visa_bg, visa_color)
        + _pill(jp_label, jp_bg, jp_color)
    )
    if job.get('salary'):
        badges_html += _pill(f"💴 {job['salary']}", '#ecfeff', '#155e75')
    if job.get('remote_policy'):
        badges_html += _pill(f"🏠 {job['remote_policy']}", '#f1f5f9', '#475569')
    if job.get('stack_ia'):
        badges_html += _pill(f"🛠️ {job['stack_ia']}", '#f8fafc', '#334155')

    score = int(job.get('score_ia', 0) or 0)
    raison = html.escape(job.get('raison_ia', ''))
    if score >= 75:
        sc_bg, sc_col = '#dcfce7', '#166534'
    elif score >= 50:
        sc_bg, sc_col = '#fef9c3', '#854d0e'
    else:
        sc_bg, sc_col = '#fee2e2', '#991b1b'

    desc_excerpt = html.escape((job.get('description') or '')[:380].strip())
    if len(job.get('description') or '') > 380:
        desc_excerpt += '...'
    desc_excerpt = desc_excerpt.replace('\n', '<br>')

    url = html.escape(job.get('url', ''))
    cta_html = (
        f'<table cellpadding="0" cellspacing="0" border="0" style="margin-top:12px;"><tr>'
        f'<td style="background:#0f172a;padding:10px 18px;border-radius:6px;">'
        f'<a href="{url}" style="color:#ffffff;text-decoration:none;font-size:13px;font-weight:700;">'
        f'Voir l\'offre &rarr;</a></td></tr></table>'
    ) if url else ''

    return f"""
    <table width="100%" cellpadding="0" cellspacing="0" border="0" style="margin-bottom:20px;border:1px solid #e2e8f0;border-collapse:collapse;background:#ffffff;">
        <tr><td style="height:5px;background:linear-gradient(90deg, #0ea5e9, #6366f1);font-size:0;line-height:0;">&nbsp;</td></tr>
        <tr><td style="padding:20px 24px;">
            <table width="100%" cellpadding="0" cellspacing="0" border="0">
                <tr>
                    <td style="vertical-align:middle;">
                        <span style="font-size:11px;font-weight:700;color:#475569;background:#f1f5f9;padding:4px 8px;border-radius:4px;">#{index}</span>
                        {_pill(src_label, src_bg, src_color)}
                    </td>
                    <td style="text-align:right;vertical-align:middle;">
                        <span style="background:{sc_bg};color:{sc_col};padding:4px 10px;border-radius:6px;font-size:12px;font-weight:700;">🤖 {score}/100</span>
                        {f'<br><span style="font-size:11px;color:#64748b;">{raison}</span>' if raison else ''}
                    </td>
                </tr>
            </table>
            <h2 style="margin:12px 0 6px 0;font-size:18px;font-weight:800;color:#0f172a;line-height:1.3;">{title}</h2>
            <p style="margin:0 0 12px 0;font-size:14px;color:#475569;">
                <strong style="color:#1e293b;">🏢 {company}</strong> &bull; 📍 {location}
            </p>
            <div style="margin-bottom:12px;">{badges_html}</div>
            {f'<div style="background:#f8fafc;border:1px solid #f1f5f9;padding:12px;color:#334155;font-size:13px;line-height:1.55;">{desc_excerpt}</div>' if desc_excerpt else ''}
            {cta_html}
        </td></tr>
    </table>
    """


def render_digest_html(jobs: list[dict[str, Any]]) -> str:
    """Construit le document HTML complet du digest."""
    overseas_count = sum(1 for j in jobs if j.get('visa_status') == 'overseas_ok')
    cards_html = ''.join(_format_job_card(job, i + 1) for i, job in enumerate(jobs))
    now_str = datetime.now().strftime('%d/%m/%Y à %H:%M')

    return f"""<html>
    <head><meta charset="utf-8"></head>
    <body style="margin:0;padding:0;background:#eef2f7;font-family:Arial,Helvetica,sans-serif;">
        <table width="100%" cellpadding="0" cellspacing="0" border="0" style="background:#eef2f7;">
            <tr><td align="center" style="padding:24px 16px;">
                <table width="640" cellpadding="0" cellspacing="0" border="0" style="background:#ffffff;border:1px solid #e2e8f0;">
                    <tr><td style="background:#0f172a;color:#ffffff;padding:28px 32px;">
                        <div style="font-size:11px;letter-spacing:0.14em;text-transform:uppercase;color:#38bdf8;">Japan IT &bull; SysAdmin &amp; DevOps Digest</div>
                        <h1 style="margin:8px 0 6px;font-size:24px;line-height:1.2;color:#ffffff;">{len(jobs)} nouvelle(s) offre(s) au Japon</h1>
                        <div style="font-size:13px;color:#94a3b8;">{now_str} &bull; 🛂 {overseas_count} avec visa/overseas OK</div>
                    </td></tr>
                    <tr><td style="padding:24px 28px;background:#f8fafc;">
                        {cards_html}
                    </td></tr>
                    <tr><td style="padding:18px 28px;color:#64748b;font-size:12px;background:#ffffff;border-top:1px solid #e2e8f0;text-align:center;">
                        job-japan &mdash; TokyoDev &bull; Japan Dev &bull; Relocate.me &bull; LinkedIn
                    </td></tr>
                </table>
            </td></tr>
        </table>
    </body>
    </html>"""


def send_email_digest(jobs: list[dict[str, Any]]) -> bool:
    """Envoie le digest HTML par SMTP. Retourne True si envoyé, False sinon."""
    if not jobs:
        print('📧 Aucune nouvelle offre à envoyer.')
        return False

    sender = EMAIL_CONFIG['from']
    recipient = EMAIL_CONFIG['to']
    password = EMAIL_CONFIG['password']
    if not sender or not recipient or not password:
        print('⚠️ Configuration SMTP incomplète (EMAIL_FROM / EMAIL_TO / EMAIL_PASSWORD), envoi ignoré.')
        return False

    html_body = render_digest_html(jobs)
    overseas_count = sum(1 for j in jobs if j.get('visa_status') == 'overseas_ok')

    msg = MIMEMultipart('alternative')
    msg['Subject'] = (
        f"🇯🇵 {len(jobs)} offre(s) DevOps/SysAdmin au Japon "
        f"({overseas_count} visa OK) - {datetime.now().strftime('%d/%m/%Y')}"
    )
    msg['From'] = formataddr((EMAIL_CONFIG['sender_name'], sender))
    msg['To'] = recipient
    msg.attach(MIMEText(html_body, 'html', 'utf-8'))

    try:
        print(f"📧 Envoi email ({len(jobs)} offres) vers {recipient}...")
        srv = smtplib.SMTP(EMAIL_CONFIG['smtp_server'], EMAIL_CONFIG['smtp_port'], timeout=30)
        srv.ehlo()
        srv.starttls()
        srv.ehlo()
        srv.login(sender, password)
        srv.send_message(msg)
        srv.quit()
        print('✅ Email envoyé !')
        return True
    except smtplib.SMTPAuthenticationError as exc:
        print(f'❌ Erreur AUTH SMTP : {exc}')
        return False
    except Exception as exc:
        print(f'❌ Erreur envoi SMTP : {exc}')
        return False
