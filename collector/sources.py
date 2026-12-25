"""One reader per kind of source. Every reader returns a list of raw ads:
{title, employer, city, url, deadline, posted, text}"""
import datetime as dt
import io
import os
import re
import zipfile
from email.utils import parsedate_to_datetime
from urllib.parse import urljoin, urldefrag, urlsplit, parse_qs, unquote, quote

from bs4 import BeautifulSoup

from . import text as T

GENERIC = re.compile(r'^(pogledni|poglednete|procitaj|prochitaj|detal|poveke|vidi|saznaj|apliciraj|konkurisi|prijavi|read more|details|more|view|novo|next|prev|\d+)\b')


def read(src, web):
    return {'links': links, 'cards': cards, 'erabota': erabota, 'pdf': pdf, 'rss': rss, 'news': news}[src['type']](src, web)


def html_links(src, url, html):
    soup = BeautifulSoup(html, 'lxml')
    if soup.base and soup.base.get('href'):
        url = urljoin(url, soup.base['href'])
    for t in soup(['script', 'style', 'noscript', 'nav', 'footer']):
        t.decompose()
    skip = re.compile(src['not'], re.I) if src.get('not') else None
    rx, must = re.compile(src['link'], re.I), re.compile(src['must'], re.I) if src.get('must') else None

    def target(a):
        u = urldefrag(urljoin(url, a['href']))[0]
        return u if rx.search(unquote(u)) else None

    groups = {}
    for a in soup.find_all('a', href=True):
        u = target(a)
        if u:
            groups.setdefault(re.sub(r'[?&](source|kid|utm_\w+)=[^&]*', '', u), []).append(a)
    out = []
    for u, anchors in groups.items():
        names = [T.clean(a.get_text(' ')) or T.clean(a.get('title') or a.get('aria-label')) for a in anchors]
        names = [n for n in names if n and not GENERIC.match(T.latin(n))]
        head = next((a.find(['h1', 'h2', 'h3', 'h4']) or a.find_parent(['h1', 'h2', 'h3', 'h4']) for a in anchors
                     if a.find(['h1', 'h2', 'h3', 'h4']) or a.find_parent(['h1', 'h2', 'h3', 'h4'])), None)
        title = T.clean(head.get_text(' ')) if head else (min(names, key=len) if names else '')
        # the card: climb until the block would contain a second ad
        box = anchors[0]
        while box.parent and box.parent.name not in ('body', 'html', '[document]'):
            others = {re.sub(r'[?&](source|kid|utm_\w+)=[^&]*', '', target(x)) for x in box.parent.find_all('a', href=True) if target(x)}
            if others - {u}:
                break
            box = box.parent
        body = T.clean(box.get_text(' | '), 1500)
        if not title or len(title) < 3 or (must and not must.search(title + ' ' + body)):
            continue
        if skip and skip.search(title):
            continue
        if 'oglasot e zavrsen' in T.latin(body) or 'oglas je istekao' in T.latin(body):
            continue
        if src.get('title'):                          # files often have no better name than 'Оглас'
            title = src['title'] + ', ' + T.clean(re.sub(r'^[\d.\s]+|\.\w+$|-', ' ', unquote(u.rsplit('/', 1)[-1])), 80)
        emp = box.find('a', href=re.compile(r'/(company|poslodavac|kompanija|firma)/'))
        out.append(dict(title=T.clean(title, 160), employer=T.clean(emp.get_text(' ')) if emp else src.get('employer', ''), url=u,
                        deadline=T.deadline_in(body), text=body))
    return out


def uploaded(url, today):
    """WordPress keeps files under /uploads/2026/12/; take the last day of that month, but not later than today."""
    m = re.search(r'/(20\d\d)/(\d\d)/(\d\d)/', url)
    if m:
        return min('-'.join(m.groups()), today)
    m = re.search(r'/uploads/(20\d\d)/(\d\d)/', url)
    if not m or not 1 <= int(m[2]) <= 12:
        return None
    y, mo = int(m[1]), int(m[2])
    end = dt.date(y + mo // 12, mo % 12 + 1, 1) - dt.timedelta(days=1)
    return min(end.isoformat(), today)


def file_text(name, data):
    """Text of a Word or PDF ad."""
    if name.endswith('.pdf'):
        from pypdf import PdfReader
        return T.clean(' '.join(p.extract_text() or '' for p in PdfReader(io.BytesIO(data)).pages[:15]))
    with zipfile.ZipFile(io.BytesIO(data)) as z:
        if z.getinfo('word/document.xml').file_size > 20_000_000:
            raise RuntimeError('file is too large')
        xml = z.read('word/document.xml')
    return T.clean(' '.join(p.get_text('') for p in BeautifulSoup(xml, 'xml').find_all('p')))


def links(src, web):
    seen, errs = {}, []
    for url in src['urls']:
        try:
            for ad in html_links(src, url, web.rendered(url) if src.get('render') else web.get(url)):
                seen.setdefault(ad['url'], ad)
        except Exception as e:
            errs.append(e)
    if errs and len(errs) == len(src['urls']):
        raise errs[0]
    ads = list(seen.values())
    if src.get('classifieds') or src.get('dated'):
        today, last = dt.date.today().isoformat(), None
        for a in ads:
            a['posted'] = uploaded(a['url'], today) or T.posted_in(a['text'], today, last if src.get('newest_first') else None) or T.any_date(a['text'])
            last = a['posted'] or last
    return ads


def html_cards(url, html):
    """NSZ: <h3>title</h3><p>employer city</p> ... 'Оглас истиче: 21.01.2027.'"""
    out = []
    for h in BeautifulSoup(html, 'lxml').find_all('h3'):
        box = h
        while box.parent and not T.deadline_in(box.get_text(' ')):
            box = box.parent
            if len(box.find_all('h3')) > 1:
                box = None
                break
        if box is None or not T.deadline_in(box.get_text(' ')):
            continue
        p = h.find_next('p')
        link = box.find('a', href=re.compile(r'/jobs?/'))
        out.append(dict(title=T.clean(h.get_text(' '), 160), employer=T.clean(p.get_text(' ')) if p else '',
                        url=urljoin(url, link['href']) if link else url, deadline=T.deadline_in(box.get_text(' ')),
                        text=T.clean(box.get_text(' '))))
    return out


def cards(src, web):
    seen = {}
    for url in src['urls']:
        for ad in html_cards(url, web.get(url)):
            seen.setdefault((ad['title'], ad['employer']), ad)
    return list(seen.values())


_LABELS = {'Занимање': 'title', 'Објавен на': 'posted', 'Валиден до': 'deadline', 'Правно лице': 'employer', 'Место': 'city', 'Забелешка': 'text'}


def html_erabota(html):
    out = []
    for cell in BeautifulSoup(html, 'lxml').find_all('td'):
        if cell.find('td') or T.clean(cell.get_text()) != 'Занимање:':
            continue
        ad = {}
        for tr in cell.find_parent('table').find_all('tr'):
            td = tr.find_all('td', recursive=False)
            key = _LABELS.get(td[0].get_text(strip=True).rstrip(':')) if len(td) > 1 else None
            if key:
                ad[key] = T.clean(td[1].get_text(' '))
        if ad.get('title'):
            for k in ('posted', 'deadline'):
                ad[k] = T.any_date(ad.get(k))
            ad['url'] = 'https://e-rabota.av.gov.mk/OglasSearch.aspx'
            ad['hint'] = f'Search for "{ad["title"]}" in the occupation box'
            out.append(ad)
    return out


def erabota(src, web):
    seen = {}
    pg = web.page(src['urls'][0])
    debug = os.getenv('DEBUG_SOURCES')
    try:
        # the page also holds a hidden "advanced" tab with the same labels, so look only at what is visible
        find = lambda js: pg.evaluate_handle("""() => { const seen = e => e.getClientRects().length > 0;
            const row = (tag, word) => [...document.querySelectorAll(tag)].filter(e => seen(e) && e.textContent.trim().startsWith(word))
                .sort((x, y) => x.textContent.length - y.textContent.length)[0]?.closest('tr');
            return %s; }""" % js).as_element()
        box = find("""[...(row('td', 'Занимање (според')?.querySelectorAll('input') || [])].find(seen)""")
        go = find("""row('a', 'Исчисти')?.querySelector('a[href^="javascript"]')""")
        if not box or not go:
            raise RuntimeError('the search form has changed')
        worked = 0
        for n, term in enumerate(src['terms']):
            if n == 4 and not worked:
                raise RuntimeError('the search form does not answer')
            box.fill(term)
            before = pg.content()
            go.scroll_into_view_if_needed(timeout=5000)
            b = go.bounding_box() or {}
            if b.get('width'):                            # a real mouse click, even if another layer covers the picture
                pg.mouse.click(b['x'] + b['width'] / 2, b['y'] + b['height'] / 2)
            else:
                go.evaluate('e => e.click()')
            for _ in range(20):
                pg.wait_for_timeout(500)
                if pg.content() != before:
                    break
            pg.wait_for_timeout(1500)
            if debug:
                html = pg.content()
                print('DEBUG', term, re.findall(r'Страна \d+ од \d+|Нема пронајдени', html)[:1], [a['title'] for a in html_erabota(html)][:3], flush=True)
            shown = html_erabota(pg.content())
            worked += not shown or any(T.latin(term) in T.latin(a['title']) for a in shown)
            for _ in range(10):                      # result pages
                for ad in html_erabota(pg.content()):
                    if T.latin(term) in T.latin(ad['title']):     # ignore a list that did not refresh
                        seen.setdefault((ad['title'], ad.get('employer'), ad.get('city')), ad)
                m = re.search(r'Страна (\d+) од (\d+)', pg.inner_text('body'))
                if not m or m[1] == m[2]:
                    break
                pg.locator('img[alt="Next"]').first.evaluate('e => e.click()')
                pg.wait_for_timeout(2500)
    finally:
        pg.close()
    return list(seen.values())


def pdf_windows(txt, size=700):
    """Pieces of a long PDF around agriculture words."""
    out, last = [], -1
    paras = [T.clean(p) for p in re.split(r'\n\s*\n|\n(?=[А-ЯЉЊЂЋЏЖЧШ„"A-Z\s]{12,}\n)', txt)]
    for i, p in enumerate(paras):
        if i > last and T.field_of(p):
            out.append(T.clean(' '.join(paras[max(0, i - 1):i + 2]), size))
            last = i + 1
    return out


def issue_number(url):
    """'Poslovi%201227.pdf' -> 1227, but also '16743_poslovi_broj_956.pdf' -> 956 (the first number is a file id)."""
    name = unquote(url.rsplit('/', 1)[-1]).lower()
    n = re.findall(r'\d+', name.split('poslovi', 1)[-1])
    return int(n[0]) if n else 0


def pdf(src, web):
    from pypdf import PdfReader
    html = web.get(src['urls'][0])
    rx = re.compile(src['link'], re.I)
    hrefs = [urljoin(src['urls'][0], a['href']) for a in BeautifulSoup(html, 'lxml').find_all('a', href=True) if rx.search(a['href'])]
    if not hrefs:
        return []
    num = issue_number
    url = max(hrefs, key=num)
    txt = '\n'.join(p.extract_text() or '' for p in PdfReader(io.BytesIO(web.get(url, binary=True))).pages)
    return [dict(title=T.clean(w, 90), employer='', url=url, deadline=None, text=w, from_pdf=True, issue=num(url)) for w in pdf_windows(txt)][:60]


def parse_feed(xml):
    out = []
    for it in BeautifulSoup(xml, 'xml').find_all(['item', 'entry']):
        ln = it.find('link')
        url = (ln.get('href') or ln.get_text(strip=True)) if ln else ''
        if urlsplit(url).netloc.endswith('google.com'):          # Google Alerts wraps the real address
            url = parse_qs(urlsplit(url).query).get('url', [url])[0]
        strip = lambda t: T.clean(BeautifulSoup(t.get_text(), 'lxml').get_text(' ')) if t else ''
        body = max((strip(t) for t in it.find_all(['description', 'encoded', 'content', 'summary'])), key=len, default='')
        when = it.find(['pubDate', 'published', 'updated'])
        try:
            when = (parsedate_to_datetime(when.get_text(strip=True)).date().isoformat() if when.name == 'pubDate' else when.get_text(strip=True)[:10]) if when else None
        except (TypeError, ValueError):
            when = None
        if url.startswith('http'):
            out.append(dict(title=T.clean(strip(it.find('title')), 160), employer='', url=url,
                            deadline=T.deadline_in(body), text=T.clean(body, 3000), posted=when))
    return out


def rss(src, web):
    return [a for u in src['urls'] for a in parse_feed(web.get(u))]


_HIRES = re.compile(r"vrabotuva(at)?\b|oglas za (vrabot|rabot)|potreb(en|na|ni|no)\b|(se )?bara(at)?\b.{0,40}(rabotni|agronom|inzener|tehnolog|veterin|berac|voza|lice)|rabotn[oia]\w* (mest|pozici)|sezonsk\w* rabotni|povik za (angaz|ekspert|izbor)")


def news(src, web):
    """Local news sites print job ads of small firms that appear nowhere else. WordPress offers every search as a feed."""
    today, seen, failed = dt.date.today().isoformat(), {}, []
    oldest = (dt.date.today() - dt.timedelta(days=src.get('max_age', 21))).isoformat()
    for site in src['sites']:
        for term in src['terms']:
            url = f'https://{site}/?s={quote(term)}&feed=rss2'
            try:
                xml = web.get(url)
            except Exception as x:
                failed.append(f'{site}: {T.clean(str(x), 40)}')
                break
            for ad in parse_feed(xml):
                if not ad.get('posted') or ad['posted'] < oldest or not _HIRES.search(T.latin(ad['title'])):
                    continue
                ad['title_agri'] = bool(T.field_of(ad['title']) or T.farm_employer(ad['title']))
                ad['via'] = site
                seen.setdefault(ad['url'], ad)
    if failed:
        print('   news sites not read today:', '; '.join(failed), flush=True)
    if len(failed) == len(src['sites']):
        raise RuntimeError('none of the news sites answered')
    return list(seen.values())


def detail(web, url):
    """(text, deadline, date placed) of one ad page."""
    name = unquote(urlsplit(url).path).lower()
    if name.endswith(('.docx', '.pdf')):
        body = file_text(name, web.get(url, binary=True))
        if os.getenv('DEBUG_SOURCES'):
            print('DEBUG FILE', name, body, flush=True)
        return T.clean(body[:4000] + ' ... ' + body[-1500:] if len(body) > 5500 else body), T.deadline_in(body), None
    soup = BeautifulSoup(web.get(url), 'lxml')
    ld = ' '.join(s.get_text() for s in soup.find_all('script', type='application/ld+json'))
    meta = soup.find('meta', property='article:published_time')
    p = re.search(r'"datePosted"\s*:\s*"(20\d\d-\d\d-\d\d)', ld) or re.match(r'(20\d\d-\d\d-\d\d)', meta.get('content', '') if meta else '')
    m = re.search(r'"validThrough"\s*:\s*"(20\d\d-\d\d-\d\d)', ld)
    for t in soup(['script', 'style', 'nav', 'header', 'footer', 'noscript', 'form']):
        t.decompose()
    body = T.clean((soup.find('main') or soup.find('article') or soup.body or soup).get_text(' '))
    placed = p[1] if p else None
    if not placed:                       # 'Published: Jan 15 2022', 'Објавен: ...'
        w = re.search(r'(published|objaven\w*|objavljen\w*|postavljen\w*|datum)[^0-9a-z]{0,4}(.{0,40}?\b20\d\d)\b', T.latin(body))
        placed = T.posted_in(w[2], dt.date.today().isoformat()) if w else None
    if len(body) > 5000:                 # the deadline is usually near the end
        body = body[:3500] + ' ... ' + body[-1500:]
    return body, (m[1] if m else T.deadline_in(body)), placed
