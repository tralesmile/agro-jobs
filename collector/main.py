"""Daily run: read sources -> keep agriculture ads -> sort with Gemini -> update the site data -> e-mail."""
import argparse
import datetime as dt
import hashlib
import json
import os
import re
import sys
from pathlib import Path
from zoneinfo import ZoneInfo

import yaml

from . import gemini, inbox, mailer, sources, text as T
from .web import Refused, Web

ROOT = Path(__file__).resolve().parent.parent
DATA = ROOT / 'site' / 'data' / 'jobs.json'
MISSES = 3        # an ad gone from its source for this many good runs is closed


def key_url(u):
    return re.sub(r'^https?://(www\.)?', '', u).split('#')[0].rstrip('/')


def job_id(ad):
    shared = 'OglasSearch' in ad['url'] or '/jobs/search' in ad['url'] or ad.get('from_pdf')
    raw = '|'.join(T.latin(ad.get(k) or '') for k in ('title', 'employer', 'city')) + key_url(ad['url'] if ad.get('from_pdf') else '') if shared else key_url(ad['url'])
    return hashlib.sha1(raw.encode()).hexdigest()[:12]


def same_job(j):
    """Key that finds one job on two sites. Needs an employer, otherwise titles are too general."""
    emp = re.sub(r'\b(dooel|doo|ad|d o o|uvoz|izvoz|eksport|import|skopje|beograd)\b', ' ', re.sub(r'[^a-z0-9]+', ' ', T.latin(j['employer'])))
    emp, title = ' '.join(emp.split()), ' '.join(re.sub(r'[^a-z0-9]+', ' ', T.latin(j['title'])).split())
    return f'{j["country"]}|{emp}|{title}|{T.latin(j["city"]).strip()[:5]}' if len(emp) > 3 else None


def collect(cfg, web):
    found, health = [], []
    srcs = list(cfg['sources'])
    feeds = [u.strip() for u in re.split(r'[\s,]+', os.getenv('ALERT_FEEDS', '')) if u.strip()]
    if feeds:
        srcs.append(dict(id='alerts', name='Google Alerts', country='', type='rss', urls=feeds))
    for s in srcs:
        try:
            ads = sources.read(s, web)
            status, note = ('ok', '') if ads else ('empty', 'no ads found today')
        except Refused as x:
            ads, status, note = [], 'refused', str(x)
        except Exception as x:
            # feed addresses are private, so their error text never reaches the public page
            why = type(x).__name__ if s['id'] == 'alerts' else T.clean(str(x).split('\n')[0], 120) or type(x).__name__
            ads, status, note = [], 'error', why
        print(f'{s["id"]:14} {status:8} {len(ads):4} {note}', flush=True)
        kept = 0
        for a in ads:
            blob = f'{a["title"]} {a.get("employer", "")} {a.get("text", "")}'
            if s.get('max_age') and not a.get('deadline'):    # public calls without a deadline count only while they are fresh
                if not a.get('posted') or (dt.date.today() - dt.date.fromisoformat(a['posted'])).days > s['max_age']:
                    continue
            if s.get('classifieds'):                   # people write anything here, so only the title counts
                if T.is_offer(a['title']) or not T.field_of(a['title']):
                    continue
                a['classified'] = True
            if T.is_seeking(a['title']) or not (s.get('all_agri') or T.field_of(blob) or T.farm_employer(f'{a["title"]} {a.get("employer", "")}')):
                continue
            a.update(card=f'{a["title"]} {a.get("text", "")}'[:600], sid=s['id'], sname=s['name'] + (f' ({a["via"]})' if a.get('via') else ''), country=s['country'] or guess_country(a['url']), public=bool(s.get('public_sector')))
            found.append(a)
            kept += 1
        health.append(dict(id=s['id'], name=s['name'], country=s['country'], status=status, note=note, seen=len(ads), kept=kept,
                           url=s.get('urls', [''])[0] if s['id'] != 'alerts' else ''))
    if os.getenv('MAIL_USER') and os.getenv('MAIL_APP_PASSWORD'):
        try:
            ads = [a for a in inbox.read() if a['sid'] != 'facebook' or T.field_of(a['text'])]
            for a in ads:
                a.update(country=guess_country(a['url'] + ' ' + a['text']), public=False)
            found += ads
            health.append(dict(id='inbox', name='Alerts in your inbox (LinkedIn, Facebook, Reklama5...)', country='', status='ok' if ads else 'empty',
                               note='' if ads else 'no alert e-mails in the last 3 days', seen=len(ads), kept=len(ads), url=''))
        except Exception as x:
            print('inbox error', type(x).__name__)
            health.append(dict(id='inbox', name='Alerts in your inbox', country='', status='error', note='could not open the mailbox', seen=0, kept=0, url=''))
    return found, health


def guess_country(s):
    t = T.latin(s)
    if re.search(r'\.mk\b|macedonia|makedonij|skopje|bitola|strumica', t):
        return 'MK'
    return 'RS' if re.search(r'\.rs\b|serbia|srbij|beograd|belgrade|novi sad', t) else ''


def to_job(a, today):
    title = a['title']
    return dict(id=job_id(a), title=T.no_contacts(title), employer=T.public_employer(a.get('employer')), city=T.no_contacts(a.get('city') or T.town_in(a.get('card') or f'{title} {a.get("employer", "")}', a['country'])),
                country=a['country'], url=a['url'], hint=a.get('hint', ''), source=a['sid'], source_name=a['sname'], also_on=[],
                field=T.field_of(title) or T.field_of(f'{a.get("employer", "")} {a.get("text", "")}') or 'general', level=T.level_of(title),
                public=a.get('public', False), fit=None, summary='', deadline=a.get('deadline'), first_seen=today, last_seen=today,
                misses=0, status='open', closed_on=None)


def wanted(v):
    return bool(v.get('is_job') and v.get('agri')) and v.get('country') != 'OTHER'


def update(old, found, health, today, sort=None, detail=None, cfg=None):
    """Pure bookkeeping, so it can be tested without the internet. Returns (jobs, new)."""
    cfg = cfg or {}
    jobs = {j['id']: j for j in old['jobs']}
    skip = dict(old.get('skipped', {}))               # ads already judged as not relevant
    fresh, touched, unscored = [], set(), []
    oldest = (dt.date.fromisoformat(today) - dt.timedelta(days=cfg.get('max_age_days', 60))).isoformat()
    too_old = lambda a: T.old_call(a['title'], int(today[:4])) or not a.get('deadline') and bool(a.get('posted')) and a['posted'] < oldest
    for a in found:
        i = job_id(a)
        if i in touched or i in skip:
            continue
        touched.add(i)
        if i in jobs:
            j = jobs[i]
            j.update(last_seen=today, misses=0)
            if a.get('deadline'):
                j['deadline'] = a['deadline']
            if j['fit'] is None and j['status'] == 'open':
                unscored.append((j, a))                # Gemini had no key or failed on the day it was found
        elif too_old(a):
            skip[i] = today
        elif not (a.get('deadline') and a['deadline'] < today):
            fresh.append(a)

    if detail:
        for a in [x for x in fresh + [a for _, a in unscored] if len(x.get('text', '')) < 1500 and x['sid'] not in ('erabota', 'nsz', 'nsz_pdf', 'news', 'linkedin', 'facebook', 'reklama5', 'kp', 'jooble')][:cfg.get('max_detail_pages', 60)]:
            try:
                body, dl, placed = detail(a['url'])
                a['posted'] = placed or a.get('posted')
                if not a['deadline']:
                    a['hint'] = T.short_deadline(body) or a.get('hint', '')
                a['text'] = body or a.get('text', '')
                a['deadline'] = a.get('deadline') or dl
            except Exception:
                pass
        for a in [x for x in fresh if too_old(x)]:
            skip[job_id(a)] = today
        # a classified ad without any date cannot be trusted to be current
        fresh = [a for a in fresh if not too_old(a) and not (a.get('classified') and not a.get('posted') and not a.get('deadline'))]
    verdicts = sort(fresh) if sort and fresh else {}

    for n, v in (sort([a for _, a in unscored]) if sort and unscored else {}).items():
        j = unscored[n][0]
        if wanted(v):
            j.update(field=v['field'] if v.get('field') in gemini.FIELDS else j['field'], level=v['level'] if v.get('level') in gemini.LEVELS else j['level'],
                     fit=max(0, min(100, int(v.get('fit') or 0))), summary=T.no_contacts(T.clean(v.get('summary'), 260)))
        else:
            del jobs[j['id']]
            skip[j['id']] = today

    index = {k: j for j in jobs.values() if j['status'] == 'open' and (k := same_job(j))}
    by_title = {f'{j["country"]}|{" ".join(T.latin(j["title"]).split())}|{T.latin(j["city"])[:5]}': j for j in jobs.values() if j['status'] == 'open' and j['city'] and len(j['title'].split()) >= 5}
    new = []
    for n, a in enumerate(fresh):
        j, v = to_job(a, today), verdicts.get(n)
        if v:
            if not wanted(v):
                skip[j['id']] = today
                continue
            for k in ('employer', 'city'):
                j[k] = j[k] or (T.public_employer if k == 'employer' else T.no_contacts)(v.get(k) or '')
            if a.get('from_pdf') and v.get('title'):
                j['title'] = T.no_contacts(T.clean(v['title'], 160))
            if not j['country'] and v.get('country') in ('MK', 'RS'):
                j['country'] = v['country']
            j['deadline'] = j['deadline'] or T.any_date(v.get('deadline') or '')
            j.update(field=v['field'] if v.get('field') in gemini.FIELDS else j['field'], level=v['level'] if v.get('level') in gemini.LEVELS else j['level'],
                     fit=max(0, min(100, int(v.get('fit') or 0))), summary=T.no_contacts(T.clean(v.get('summary'), 260)))
        elif a.get('title_agri') is False:
            continue                                   # a news story that only Gemini can judge; tried again tomorrow
        elif a.get('from_pdf'):
            continue                                   # a raw piece of PDF is not readable without Gemini
        if j['deadline'] and j['deadline'] < today:
            skip[j['id']] = today
            continue
        k = same_job(j)
        if a.get('classified') and any(x['source'] == j['source'] and T.latin(x['title']) == T.latin(j['title']) and x['city'] == j['city'] for x in new):
            continue                                   # the same classified ad placed twice
        words = T.latin(j['title']).split()
        k2 = f'{j["country"]}|{" ".join(words)}|{T.latin(j["city"])[:5]}' if len(words) >= 5 and j['city'] else None
        if k2 and k2 in by_title and by_title[k2]['source'] != j['source'] and not (by_title[k2]['employer'] and j['employer'] and k and same_job(by_title[k2]) and len(words) < 7):
            k, index[k or k2] = k or k2, by_title[k2]
        if k and k in index and index[k]['source'] != j['source']:
            twin = index[k]
            if all(x['url'] != j['url'] for x in twin['also_on']):
                twin['also_on'].append(dict(name=j['source_name'], url=j['url']))
            twin.update(deadline=twin['deadline'] or j['deadline'], last_seen=today, misses=0)
            continue
        if k:
            index[k] = j
        if k2:
            by_title[k2] = j
        jobs[j['id']] = j
        new.append(j)

    good = {h['id'] for h in health if h['status'] == 'ok'}
    month_ago = (dt.date.fromisoformat(today) - dt.timedelta(days=30)).isoformat()
    for j in jobs.values():
        if j['status'] == 'closed':
            if j['last_seen'] == today and j['deadline'] and j['deadline'] >= today:
                j.update(status='open', closed_on=None)       # the employer extended the deadline
            continue
        listed = j['source'] in good and j['source'] not in ('nsz_pdf', 'news')
        if listed and j['last_seen'] != today:
            j['misses'] += 1
        gone = listed and j['misses'] >= MISSES and not (j['deadline'] and j['also_on'])
        stale = not j['deadline'] and not listed and j['last_seen'] < month_ago
        if (j['deadline'] and j['deadline'] < today) or gone or stale:
            j.update(status='closed', closed_on=today)
    limit = (dt.date.fromisoformat(today) - dt.timedelta(days=cfg.get('keep_closed_days', 180))).isoformat()
    keep = [j for j in jobs.values() if j['status'] == 'open' or (j['closed_on'] or today) >= limit]
    keep.sort(key=lambda j: (j['status'] != 'open', j['deadline'] or '9999', j['title']))
    skip = {k: d for k, d in skip.items() if d >= limit}
    return keep, new, skip


def mine_only(j, cfg):
    return j['country'] in (cfg.get('email_countries') or ['MK', 'RS']) and not j.get('mailed')


def due(old, now=None):
    """GitHub starts scheduled runs hours late or not at all, so many are planned and this decides which one works.
    'morning' from 05:00 Skopje time, 'evening' from 16:00, each once a day."""
    now = now or dt.datetime.now(ZoneInfo('Europe/Skopje'))
    today = now.date().isoformat()
    if now.hour >= 5 and old.get('mailed_on') != today:
        return 'morning'
    if now.hour >= 16 and old.get('evening_on') != today:
        return 'evening'
    return None


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--no-email', action='store_true')
    ap.add_argument('--only', help='comma-separated source ids, for testing')
    opt = ap.parse_args()
    cfg = yaml.safe_load((ROOT / 'config.yml').read_text('utf8'))
    if opt.only:
        cfg['sources'] = [s for s in cfg['sources'] if s['id'] in opt.only.split(',')]
    old = json.loads(DATA.read_text('utf8')) if DATA.exists() else {'jobs': []}
    today = dt.datetime.now(ZoneInfo('Europe/Skopje')).date().isoformat()
    evening = False
    if os.getenv('RUN_BY') == 'schedule':
        slot = due(old)
        if not slot:
            print('nothing is due now')
            return
        evening = slot == 'evening'
    web, extra = Web(), []
    try:
        found, health = collect(cfg, web)
        ai = gemini.Gemini(os.getenv('PROFILE') or cfg['profile'])

        def sort(ads):
            if not ai.key:
                return {}
            try:
                return ai.sort(ads)
            except Exception as x:
                extra.append(('Gemini', T.clean(str(x), 100) + ', so today\'s ads were sorted by keywords only'))
                return {}
        jobs, new, skip = update(old, found, health, today, sort, lambda u: sources.detail(web, u), cfg)
    finally:
        web.close()
    if opt.only:                                       # keep the other sources' status
        ids = {h['id'] for h in health}
        health += [h for h in old.get('sources', []) if h['id'] not in ids]
    out = dict(updated=dt.datetime.now(dt.timezone.utc).isoformat(timespec='minutes'), mailed_on=old.get('mailed_on', ''), evening_on=old.get('evening_on', ''), jobs=jobs, sources=health,
               by_hand=cfg['by_hand'], skipped=skip)
    save = lambda: DATA.write_text(json.dumps(out, ensure_ascii=False, indent=1), 'utf8')
    save()
    opened = [j for j in jobs if j['status'] == 'open']
    print(f'{len(new)} new, {len(opened)} open, {len(jobs) - len(opened)} closed')
    if evening:
        out['evening_on'] = today
        save()
        if not any(mine_only(j, cfg) for j in opened):
            print('nothing new this evening, so no second e-mail')
            return
    if opt.no_email or not (os.getenv('MAIL_USER') and os.getenv('MAIL_APP_PASSWORD')):
        print('e-mail skipped')
        return
    soon = (dt.date.today() + dt.timedelta(days=3)).isoformat()
    only = cfg.get('email_countries') or ['MK', 'RS']
    mine = lambda j: j['country'] in only
    unsent = [j for j in opened if mine(j) and not j.get('mailed')]      # also ads from test runs or a day when the e-mail failed
    ids = {j['id'] for j in unsent}
    closing = [j for j in opened if j['deadline'] and j['deadline'] <= soon and j['id'] not in ids and mine(j)]
    problems = [(h['name'], h['note']) for h in health if h['status'] in ('error', 'refused') and h['country'] in [*only, '']] + extra
    try:
        mailer.send(*mailer.build(unsent, closing, problems, sum(map(mine, opened)),
                                    os.getenv('SITE_URL', ''), ' and '.join(mailer.FLAG[c] for c in only)))
        print('e-mail sent')
        for j in unsent:
            j['mailed'] = True
        out['mailed_on'] = today
        if dt.datetime.now(ZoneInfo('Europe/Skopje')).hour >= 16:
            out['evening_on'] = today
        save()
    except Exception as x:
        print(f'::error::The e-mail could not be sent ({type(x).__name__}). Check MAIL_USER and MAIL_APP_PASSWORD.')
        (ROOT / '.mail_failed').touch()                # the site is still published; the run is marked failed at the end


if __name__ == '__main__':
    sys.exit(main())
