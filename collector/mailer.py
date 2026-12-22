"""The daily e-mail."""
import datetime as dt
import os
import re
import smtplib
from email.message import EmailMessage
from html import escape as e

FLAG = {'MK': 'Macedonia', 'RS': 'Serbia'}


def safe(u):
    return e(u, quote=True) if u.startswith(('https://', 'http://')) else '#'


def day(iso):
    return dt.date.fromisoformat(iso).strftime('%-d %b %Y') if iso else 'no deadline given'


def row(j):
    who = ', '.join(x for x in (j['employer'], j['city'] or FLAG.get(j['country'], '')) if x)
    fit = f'<b style="color:#1f6b35">{j["fit"]}% match</b> &nbsp; ' if j.get('fit') is not None else ''
    return (f'<tr><td style="padding:12px 0;border-bottom:1px solid #dfe5da"><a href="{safe(j["url"])}" style="font-size:17px;color:#14301d;font-weight:bold">'
            f'{e(j["title"])}</a><br>{e(who)}<br>{fit}Apply by: {day(j["deadline"])} &nbsp; <span style="color:#66705f">{e(j["source_name"])}</span>'
            + (f'<br><b style="color:#a3134a">{e(j["hint"])}</b>' if j.get('hint', '').startswith('Apply quickly') else '')
            + (f'<br>{e(j["summary"])}' if j.get('summary') else '') + '</td></tr>')


def escape_where(w):
    return ' in ' + e(w) if w else ''


def build(new, closing, problems, total_open, site, where=''):
    order = sorted(new, key=lambda j: (-(j.get('fit') or 0), j['deadline'] or '9'))
    subject = (f'{len(new)} new agriculture job{"s" if len(new) != 1 else ""}' if new else 'No new agriculture jobs today') + (f', {len(closing)} closing soon' if closing else '')
    h = [f'<div style="font-family:Arial,sans-serif;font-size:15px;line-height:1.5;color:#222;max-width:640px"><p>{total_open} ads are open right now{escape_where(where)}.'
         + (f' <a href="{safe(site)}">See every ad with filters</a>.' if site else '') + '</p>']
    if order:
        h.append('<h2 style="font-size:19px">New today</h2><table width="100%" cellspacing="0">' + ''.join(map(row, order[:40])) + '</table>')
        if len(order) > 40:
            h.append(f'<p>And {len(order) - 40} more on the site.</p>')
    if closing:
        h.append('<h2 style="font-size:19px">Closing in the next 3 days</h2><table width="100%" cellspacing="0">' + ''.join(map(row, closing[:20])) + '</table>')
    if problems:
        h.append('<h2 style="font-size:19px">Sources that could not be read today</h2><ul>' + ''.join(f'<li>{e(n)}: {e(w)}</li>' for n, w in problems) + '</ul>')
    text = '\n'.join([subject, ''] + [f'- {j["title"]} | {j["employer"]} | {j["city"]} | {day(j["deadline"])}\n  {j["url"]}' for j in order + closing] + ['', site or ''])
    return subject, text, ''.join(h) + '</div>'


def recipients(value):
    """One or more addresses, separated by commas, semicolons, spaces or new lines."""
    return list(dict.fromkeys(a for a in re.split(r'[,;\s]+', value or '') if '@' in a))


def send(subject, text, html):
    user, pw, to = os.getenv('MAIL_USER'), os.getenv('MAIL_APP_PASSWORD'), os.getenv('MAIL_TO') or os.getenv('MAIL_USER')
    with smtplib.SMTP_SSL(os.getenv('SMTP_HOST') or 'smtp.gmail.com', 465, timeout=60) as s:
        s.login(user, pw)
        for address in recipients(to):                    # one e-mail each, so nobody sees the other addresses
            m = EmailMessage()
            m['Subject'], m['From'], m['To'] = subject, f'Agro jobs <{user}>', address
            m.set_content(text)
            m.add_alternative(html, subtype='html')
            s.send_message(m)
