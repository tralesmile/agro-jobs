"""Reads job-alert e-mails that LinkedIn, Facebook, Reklama5 and others send YOU.
Read-only: nothing is marked, moved or deleted. Only links are kept, without tracking codes."""
import datetime as dt
import email
import imaplib
import os
import re
from email.header import decode_header, make_header
from urllib.parse import unquote

from bs4 import BeautifulSoup

from . import text as T

# sender domain -> (source id, name, link pattern, clean address)
ALERTS = [
    ('linkedin.com', 'linkedin', 'LinkedIn', r'linkedin\.com/(?:comm/)?jobs/view/(?:[\w%-]*?-)?(\d{6,})', 'https://www.linkedin.com/jobs/view/{0}'),
    ('facebookmail.com', 'facebook', 'Facebook groups', r'facebook\.com/groups/([\w.]+)/(?:permalink|posts)/(\d+)', 'https://www.facebook.com/groups/{0}/posts/{1}'),
    ('reklama5.mk', 'reklama5', 'Reklama5', r'reklama5\.mk/AdDetails[^\s"\'<>]*?[?&]ad=(\d+)', 'https://reklama5.mk/AdDetails?ad={0}'),
    ('kupujemprodajem.com', 'kp', 'KupujemProdajem', r'kupujemprodajem\.com/([\w/-]+/oglas/\d+)', 'https://www.kupujemprodajem.com/{0}'),
    ('halooglasi.com', 'halo', 'Halo Oglasi', r'halooglasi\.com/(posao/[\w/-]+/\d{8,})', 'https://www.halooglasi.com/{0}'),
    ('infostud.com', 'infostud_mail', 'Infostud alert', r'poslovi\.infostud\.com/(posao/[^\s"\'<>?&]+/\d+)', 'https://poslovi.infostud.com/{0}'),
    ('jooble.org', 'jooble', 'Jooble alert', r'((?:rs|mk)\.jooble\.org/jdp/-?\d+)', 'https://{0}'),
]


def parse(msg):
    sender = email.utils.parseaddr(msg.get('From', ''))[1].lower()
    rule = next((a for a in ALERTS if sender.endswith('@' + a[0]) or sender.endswith('.' + a[0])), None)
    if not rule:
        return []
    _, sid, name, rx, fmt = rule
    html = ''
    for part in msg.walk():
        if part.get_content_type() == 'text/html':
            html += (part.get_payload(decode=True) or b'').decode(part.get_content_charset() or 'utf-8', 'replace')
    out = {}
    for a in BeautifulSoup(html, 'lxml').find_all('a', href=True):
        m = re.search(rx, unquote(unquote(a['href'])))
        if not m:
            continue
        url, label = fmt.format(*m.groups()), T.clean(a.get_text(' '), 160)
        box = a.find_parent(['td', 'div', 'li']) or a
        ctx = T.clean(box.get_text(' | '), 600)
        cur = out.setdefault(url, dict(title='', employer='', url=url, deadline=None, text='', sid=sid, sname=name))
        if sid == 'facebook':
            # posts carry people's names; the public page only says where the post is
            cur['title'] = 'Facebook group post'
            cur['text'] = T.clean(cur['text'] + ' ' + ctx, 900)
        else:
            if len(label) > len(cur['title']) and len(label) < 140:
                cur['title'] = label
            cur['text'] = max(cur['text'], ctx, key=len)
    return [a for a in out.values() if a['title']]


def read(days=3):
    user, pw = os.getenv('MAIL_USER'), os.getenv('MAIL_APP_PASSWORD')
    box = imaplib.IMAP4_SSL(os.getenv('IMAP_HOST') or 'imap.gmail.com')
    ads = []
    try:
        box.login(user, pw)
        box.select(os.getenv('MAIL_FOLDER') or 'INBOX', readonly=True)
        since = (dt.date.today() - dt.timedelta(days=days)).strftime('%d-%b-%Y')
        for dom, *_ in ALERTS:
            ok, data = box.search(None, 'SINCE', since, 'FROM', f'"{dom}"')
            for n in (data[0].split() if ok == 'OK' and data[0] else [])[-40:]:
                ok, raw = box.fetch(n, '(BODY.PEEK[])')
                if ok == 'OK' and raw and raw[0]:
                    ads += parse(email.message_from_bytes(raw[0][1]))
    finally:
        try:
            box.logout()
        except Exception:
            pass
    return ads
