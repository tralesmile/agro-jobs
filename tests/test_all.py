import email.message
import http.server
import threading

import pytest

from collector import inbox, mailer, main as M, sources as S, text as T
from collector.web import Refused, Web


# ---------- text
@pytest.mark.parametrize('s,f', [
    ('Инженер-агроном', 'crops'), ('Дипломирани инжењер пољопривреде за ратарство', 'crops'), ('Stručnjak za zaštitu bilja', 'crops'),
    ('Радник на фарми музних крава', 'livestock'), ('Ветеринар', 'vet'), ('Инженер технолог за прехранбени производи', 'food'),
    ('Шумарски инженер', 'forestry'), ('Министерство за земјоделство, шумарство и водостопанство', 'general'),
    ('Фармацевт', None), ('Pharmaceutical sales, farmaceutska kuća', None), ('Програмер', None), ('Семеен лекар', None), ('Возач', None), ('Новинар', None), ('Винар', 'food')])
def test_field(s, f):
    assert T.field_of(s) == f


def test_dates_and_privacy():
    assert T.deadline_in('Скопје Активен до: 01.01.2027') == '2027-01-01'
    assert T.deadline_in('Оглас истиче: 21.01.2027.') == '2027-01-21'
    assert T.deadline_in('Објавен 1.2.2026') is None
    assert T.no_contacts('Јавете се 076 487 048 или a.b@c.mk до 01.01.2027') == 'Јавете се или до 01.01.2027'
    assert T.public_employer('Индивидуален земјоделец АВИН Петар Петров') == 'Индивидуален земјоделец'
    assert T.is_seeking('Baram rabota kako agronom') and not T.is_seeking('Potreben agronom')


# ---------- page readers
KARIERA = '''<main><div><article><a href="/job/AA1/frizer"><img alt="x"></a><a href="/company/X/salon">Салон</a><h3><a href="/job/AA1/frizer">Фризер</a></h3><span>Скопје</span><span>Активен до: 26.12.2026</span><a href="/job/AA1/frizer">Погледни оглас</a></article>
<article><a href="/job/BB2/agronom"></a><a href="/company/Y/pm">Плант-микс</a><h3><a href="/job/BB2/agronom">Агроном</a></h3><span>Скопје</span><span>Активен до: 01.01.2027</span><a href="/job/BB2/agronom">Погледни оглас</a></article>
<article><h3><a href="/job/CC3/x">Агроном стар</a></h3><span>Огласот е завршен</span></article></div></main>'''


def test_links():
    ads = S.html_links({'link': '/job/[^/]+/[^/]+'}, 'https://kariera.mk/', KARIERA)
    assert [(a['title'], a['employer'], a['deadline'], a['url']) for a in ads] == [
        ('Фризер', 'Салон', '2026-12-26', 'https://kariera.mk/job/AA1/frizer'), ('Агроном', 'Плант-микс', '2027-01-01', 'https://kariera.mk/job/BB2/agronom')]


def test_nsz_cards():
    h = ''.join(f'<div class="r"><div><figure></figure><div><h3>{t}</h3><p>{e}</p></div></div><p>Оглас истиче: {d}.</p></div>' for t, e, d in
                [('Агроном', 'А ДОО Вршац', '24.12.2026'), ('Возач', 'Б Ниш', '20.01.2027')])
    ads = S.html_cards('https://nsz.gov.rs/x', f'<main><h2>Послови ( 2 )</h2><div>{h}</div></main>')
    assert [(a['title'], a['employer'], a['deadline']) for a in ads] == [('Агроном', 'А ДОО Вршац', '2026-12-24'), ('Возач', 'Б Ниш', '2027-01-20')]


def test_feed_unwraps_google():
    x = '<feed><entry><title>&lt;b&gt;Агроном&lt;/b&gt; оглас</title><link href="https://www.google.com/url?rct=j&amp;url=https://firma.mk/oglas/1&amp;ct=ga"/><content>Рок 10.01.2027</content></entry></feed>'
    a = S.parse_feed(x)[0]
    assert (a['title'], a['url'], a['deadline']) == ('Агроном оглас', 'https://firma.mk/oglas/1', '2027-01-10')


def mail(sender, html):
    m = email.message.EmailMessage()
    m['From'] = sender
    m.set_content('x')
    m.add_alternative(html, subtype='html')
    return m


def test_inbox_keeps_only_clean_links():
    li = inbox.parse(mail('LinkedIn <jobalerts-noreply@linkedin.com>', '<td><a href="https://www.linkedin.com/comm/jobs/view/4012345678/?trackingId=SECRET&otpToken=TOK">Agronomist</a> Firma, Skopje</td><a href="https://www.linkedin.com/comm/unsubscribe?x=1">Unsubscribe</a>'))
    assert [(a['title'], a['url']) for a in li] == [('Agronomist', 'https://www.linkedin.com/jobs/view/4012345678')]
    fb = inbox.parse(mail('Facebook <groupupdates@facebookmail.com>', '<div>Petar Petrov: потребен агроном <a href="https://www.facebook.com/groups/agro.mk/permalink/99887766/?notif_id=1">See post</a></div>'))
    assert fb[0]['url'] == 'https://www.facebook.com/groups/agro.mk/posts/99887766' and 'Petar' not in fb[0]['title']
    assert inbox.parse(mail('x@evil-linkedin.com', '<a href="https://www.linkedin.com/jobs/view/4012345678">x</a>')) == []


# ---------- bookkeeping
def ad(title='Агроном', sid='a', url='https://a.mk/1', dl='2027-01-10', emp='Агро Фирма ДООЕЛ', **k):
    return dict(title=title, employer=emp, city='Скопје', url=url, deadline=dl, text='', sid=sid, sname=sid.upper(), country='MK', **k)


OK = [dict(id='a', status='ok'), dict(id='b', status='ok')]


def test_life_of_an_ad():
    jobs, new, _ = M.update({'jobs': []}, [ad(), ad(sid='b', url='https://b.mk/9', emp='АГРО ФИРМА')], OK, '2026-12-22')
    assert len(jobs) == len(new) == 1 and jobs[0]['also_on'][0]['url'] == 'https://b.mk/9'
    jobs, new, _ = M.update({'jobs': jobs}, [ad()], OK, '2026-12-23')
    assert not new and jobs[0]['first_seen'] == '2026-12-22'
    jobs, _, _ = M.update({'jobs': jobs}, [], OK, '2027-01-11')
    assert jobs[0]['status'] == 'closed'
    jobs, _, _ = M.update({'jobs': jobs}, [ad(dl='2027-02-01')], OK, '2027-01-12')
    assert jobs[0]['status'] == 'open' and jobs[0]['deadline'] == '2027-02-01'


def test_broken_source_does_not_close_ads():
    jobs, _, _ = M.update({'jobs': []}, [ad(dl=None)], OK, '2026-12-01')
    for d in range(2, 9):
        jobs, _, _ = M.update({'jobs': jobs}, [], [dict(id='a', status='error')], f'2026-12-0{d}')
    assert jobs[0]['status'] == 'open'
    for d in (10, 11, 12):
        jobs, _, _ = M.update({'jobs': jobs}, [], OK, f'2026-12-{d}')
    assert jobs[0]['status'] == 'closed'


def test_gemini_verdicts():
    v = {0: dict(is_job=True, agri=True, field='crops', level='degree', fit=88, summary='Advise farmers, call 070 123 456', employer='', city=''), 1: dict(is_job=False, agri=True, field='crops', level='manual', fit=0, summary='')}
    two = [ad(), ad('Продавам трактор', url='https://a.mk/2')]
    jobs, new, skip = M.update({'jobs': []}, two, OK, '2026-12-22', lambda ads: v)
    assert len(jobs) == 1 and jobs[0]['fit'] == 88 and '070' not in jobs[0]['summary'] and len(skip) == 1
    calls = []
    M.update({'jobs': jobs, 'skipped': skip}, two, OK, '2026-12-23', lambda ads: calls.append(ads) or {})
    assert not calls                                   # nothing is paid for twice


def test_mail_escapes():
    jobs, new, _ = M.update({'jobs': []}, [ad('<script>x</script> Агроном')], OK, '2026-12-22')
    subject, text, html = mailer.build(new, [], [('B', 'HTTP 500')], 1, 'https://x.github.io/y/')
    assert subject == '1 new agriculture job' and '<script>' not in html and 'HTTP 500' in html
    assert mailer.build([], [], [], 0, '')[0] == 'No new agriculture jobs today'


# ---------- a small local website, including a copy of how the e-rabota form behaves
CARD = '<td><table><tr><td> <span>Занимање:</span> </td><td><b>{t}</b></td><td><a href=""></a></td></tr><tr><td>Објавен на:</td><td>09.12.2026</td></tr><tr><td>Валиден до:</td><td>08.03.2027</td></tr><tr><td>Правно лице:</td><td>{e}</td></tr><tr><td>Место:</td><td>Прилеп</td></tr><tr><td>E-mail:</td><td>a@b.mk</td></tr></table></td>'
ERABOTA = '''<table><tr><td>Центар</td><td><input type="text"></td></tr><tr><td>Занимање (според НКЗ)</td><td><table><tr><td><input type="text" id="z"></td></tr></table></td></tr>
<tr><td><a href="OglasSearch.aspx">Исчисти</a></td><td><a href="javascript:;" id="go">GO</a></td></tr></table><div style="display:none"><table><tr><td>Занимање (според НКЗ)</td><td><input type="text"></td></tr><tr><td><a href="OglasSearch.aspx">Исчисти</a></td><td><a href="javascript:;">GO</a></td></tr></table></div><div id="r"></div><script>
const all=[%s];let hit=[],p=0;const r=document.getElementById('r');
function show(){r.innerHTML=hit.length?'Страна '+(p+1)+' од '+hit.length+' <img alt="Next" width=9 height=9><table><tr>'+hit[p][1]+'</tr></table>':'Нема пронајдени записи.';const n=r.querySelector('img');if(n)n.onclick=()=>{p++;setTimeout(show,300)}}
document.getElementById('go').onclick=()=>{const q=document.getElementById('z').value;hit=all.filter(x=>x[0].toLowerCase().includes(q));p=0;setTimeout(show,400)}</script>'''


@pytest.fixture(scope='module')
def site():
    import json
    rows = ','.join(json.dumps([t, CARD.format(t=t, e=e)], ensure_ascii=False) for t, e in [('Инженер-агроном', 'Зигот'), ('Земјоделски работник', 'Борец'), ('Земјоделски техничар', 'Витториа'), ('Правник', 'X')])

    class H(http.server.BaseHTTPRequestHandler):
        def log_message(self, *a): pass

        def do_GET(self):
            code, body = {'/robots.txt': (200, 'User-agent: *\nDisallow: /private*\n'), '/list': (200, KARIERA), '/er': (200, ERABOTA % rows), '/blocked': (403, 'no')}.get(self.path, (404, ''))
            self.send_response(code)
            self.send_header('Content-Type', 'text/plain' if self.path == '/robots.txt' else 'text/html; charset=utf-8')
            self.end_headers()
            self.wfile.write(body.encode())
    s = http.server.ThreadingHTTPServer(('127.0.0.1', 0), H)
    threading.Thread(target=s.serve_forever, daemon=True).start()
    yield f'http://127.0.0.1:{s.server_port}'
    s.shutdown()


def test_politeness(site):
    w = Web()
    with pytest.raises(Refused):
        w.get(site + '/private/1')
    with pytest.raises(Refused):
        w.get(site + '/blocked')


def test_erabota_form(site):
    w = Web()
    try:
        ads = S.erabota({'urls': [site + '/er'], 'terms': ['агроном', 'овошт', 'земјодел']}, w)
    finally:
        w.close()
    assert [(a['title'], a['employer'], a['city'], a['deadline']) for a in ads] == [('Инженер-агроном', 'Зигот', 'Прилеп', '2027-03-08'), ('Земјоделски работник', 'Борец', 'Прилеп', '2027-03-08'), ('Земјоделски техничар', 'Витториа', 'Прилеп', '2027-03-08')]


def test_whole_collect(site):
    cfg = {'sources': [dict(id='k', name='K', country='MK', type='links', link='/job/[^/]+/[^/]+', urls=[site + '/list']), dict(id='x', name='X', country='MK', type='links', link='x', urls=[site + '/blocked'])]}
    found, health = M.collect(cfg, Web())
    assert [a['title'] for a in found] == ['Агроном'] and [h['status'] for h in health] == ['ok', 'refused']


def test_gemini_call(monkeypatch):
    import json
    from collector import gemini

    class R:
        ok, status_code = True, 200
        def __init__(s, d): s.d = d
        def json(s): return s.d
        def raise_for_status(s): pass
    monkeypatch.setenv('GEMINI_API_KEY', 'k')
    monkeypatch.setattr(gemini.time, 'sleep', lambda *_: None)
    G = ['generateContent']
    monkeypatch.setattr(gemini.requests, 'get', lambda *a, **k: R({'models': [{'name': 'models/' + n, 'supportedGenerationMethods': G} for n in ('gemini-9-pro', 'gemini-3.1-flash-lite', 'gemini-3.5-flash-lite', 'gemini-4-flash-lite-preview')]}))
    seen = []

    def post(url, headers, json: dict, timeout):
        seen.append(url)
        n = [int(x) for x in __import__('re').findall(r'<ad n="(\d+)">', json['contents'][0]['parts'][0]['text'])]
        return R({'candidates': [{'content': {'parts': [{'text': __import__('json').dumps([{'n': i, 'fit': 50} for i in n])}]}}]})
    monkeypatch.setattr(gemini.requests, 'post', post)
    out = gemini.Gemini('me').sort([ad(url=f'https://a.mk/{i}') for i in range(15)])
    assert len(out) == 15 and len(seen) == 2 and 'gemini-3.5-flash-lite:generateContent' in seen[0]


def test_pdf_pieces():
    w = S.pdf_windows('Медицина\n\nЛекар опште праксе, Ниш\n\nПољопривреда\n\nЗИ ФАРМ ДОО\n\nДипломирани инжењер пољопривреде, рок 30.12.2026.\n\nТрговина\n\nПродавац')
    assert any('инжењер пољопривреде' in x for x in w) and not any('Лекар опште' in x and 'инжењер' in x for x in w)


def test_when_an_ad_was_placed():
    t = '2026-12-22'
    assert T.posted_in('Published: Jan 15 2022 03:16 | Jan 15 03:16', t) == '2022-01-15'
    assert T.posted_in('07 јан. 16:45 Земјоделство', t) == '2026-01-07'
    assert T.posted_in('24 дек', t) == '2025-12-24' and T.posted_in('21 јуна', t) == '2026-06-21'
    assert T.posted_in('15 дец', t, '2026-06-21') == '2025-12-15'
    assert T.posted_in('pre 6 meseci', t) < '2026-07-01' and T.posted_in('danas', t) == t and T.posted_in('Малина', t) is None


def test_old_and_undated_classifieds_are_dropped():
    c = lambda n, **k: ad(url=f'https://a.mk/{n}', title=f'Агроном {n}', dl=None, classified=True, **k)
    pages = {'https://a.mk/1': ('t', None, '2022-01-15'), 'https://a.mk/2': ('t', None, '2026-12-20'), 'https://a.mk/3': ('t', None, None)}
    jobs, new, skip = M.update({'jobs': []}, [c(1), c(2), c(3), c(4, posted='2026-02-01')], OK, '2026-12-22', None, lambda u: pages[u])
    assert [j['title'] for j in new] == ['Агроном 2'] and len(skip) == 2
    assert T.is_offer('Vrsam sreduvanje na dvor') and T.is_offer('Prodavam traktor') and not T.is_offer('Se bara agronom')


def test_unscored_ads_are_scored_later():
    jobs, _, _ = M.update({'jobs': []}, [ad()], OK, '2026-12-22')
    v = {0: dict(is_job=True, agri=True, field='crops', level='degree', fit=90, summary='x')}
    jobs, new, _ = M.update({'jobs': jobs}, [ad()], OK, '2026-12-23', lambda ads: v)
    assert not new and jobs[0]['fit'] == 90


def test_newest_pdf_issue():
    u = ['https://nsz.gov.rs/live/digitalAssets/16/16743_poslovi_broj_956.pdf', 'https://nsz.gov.rs/f/2026/Poslovi%201227.pdf', 'https://nsz.gov.rs/f/2025/Poslovi,%20broj%201132-1133.pdf']
    assert [S.issue_number(x) for x in u] == [956, 1227, 1132] and max(u, key=S.issue_number) == u[1]


def test_mail_goes_to_everyone_and_only_for_macedonia(monkeypatch, tmp_path):
    import json, sys
    from collector import main as main_mod
    sent = []

    class Smtp:
        def __init__(s, *a, **k): pass
        def __enter__(s): return s
        def __exit__(s, *a): pass
        def login(s, *a): pass
        def send_message(s, m): sent.append(m)
    monkeypatch.setattr(mailer.smtplib, 'SMTP_SSL', Smtp)
    for k, v in dict(MAIL_USER='me@x.mk', MAIL_APP_PASSWORD='p', MAIL_TO='a@x.mk, b@x.mk;c@x.mk').items():
        monkeypatch.setenv(k, v)
    monkeypatch.delenv('GEMINI_API_KEY', raising=False)
    rs = ad('Agronom Srbija', url='https://b.rs/1', emp='Druga Firma', sid='b') | {'country': 'RS'}
    health = [dict(id='a', name='A', country='MK', status='ok', note=''), dict(id='b', name='SerbianSite', country='RS', status='error', note='HTTP 500')]
    monkeypatch.setattr(main_mod, 'collect', lambda c, w: ([ad(dl='2099-01-01'), rs | {'deadline': '2099-01-01'}], health))
    monkeypatch.setattr(main_mod.sources, 'detail', lambda w, u: ('', None, None))
    monkeypatch.setattr(main_mod, 'DATA', tmp_path / 'jobs.json')
    monkeypatch.setattr(sys, 'argv', ['x'])
    main_mod.main()
    assert [m['To'] for m in sent] == ['a@x.mk', 'b@x.mk', 'c@x.mk']
    body = sent[0].get_body(('html',)).get_content()
    assert sent[0]['Subject'] == '1 new agriculture job' and 'Srbija' not in body and 'SerbianSite' not in body and '1 ads are open right now in Macedonia' in body
    assert len(json.loads((tmp_path / 'jobs.json').read_text())['jobs']) == 2      # the page keeps both countries
    monkeypatch.setenv('RUN_BY', 'schedule')
    monkeypatch.setattr(main_mod, 'due', lambda old: 'evening')
    main_mod.main()
    assert len(sent) == 3                              # a backup run does not repeat the e-mail
    monkeypatch.setenv('RUN_BY', 'workflow_dispatch')
    main_mod.main()
    assert len(sent) == 6 and sent[-1]['Subject'].startswith('No new')     # and no ad is announced twice


def test_word_ads():
    import io, zipfile
    src = {'link': r'/uploads/20\d\d/\d\d/[\d.]*Оглас[^/]*\.docx$', 'title': 'Јавен оглас', 'employer': 'АПРЗ'}
    page = '<p><a href="/wp-content/uploads/2026/12/2.%D0%9E%D0%B3%D0%BB%D0%B0%D1%81-za-22.docx">Оглас</a> <a href="/wp-content/uploads/2026/12/prijava.docx">Пријава</a></p>'
    ads = S.html_links(src, 'https://agencija.gov.mk/', page)
    assert len(ads) == 1 and ads[0]['title'] == 'Јавен оглас, Оглас za 22' and ads[0]['employer'] == 'АПРЗ'
    assert S.uploaded(ads[0]['url'], '2026-12-22') == '2026-12-22' and S.uploaded('/uploads/2026/01/x', '2026-12-22') == '2026-01-31'
    b = io.BytesIO()
    with zipfile.ZipFile(b, 'w') as z:
        z.writestr('word/document.xml', '<w:document xmlns:w="http://x"><w:p><w:r><w:t>Агро</w:t></w:r><w:r><w:t>ном</w:t></w:r></w:p><w:p><w:r><w:t>Битола</w:t></w:r></w:p></w:document>')
    assert S.file_text('a.docx', b.getvalue()) == 'Агроном Битола'


def test_short_deadline():
    s = T.short_deadline('изнесува 3 работни денови сметано од денот на објавувањето на огласот')
    assert '3 working days' in s
    assert T.short_deadline('пробна работа 30 дена') == ''


def test_when_a_run_is_due():
    import datetime as dt
    at = lambda h: dt.datetime(2026, 12, 25, h)
    assert M.due({}, at(4)) is None and M.due({}, at(6)) == 'morning' and M.due({'mailed_on': '2026-12-24'}, at(12)) == 'morning'
    done = {'mailed_on': '2026-12-25'}
    assert M.due(done, at(12)) is None and M.due(done, at(17)) == 'evening' and M.due({**done, 'evening_on': '2026-12-25'}, at(20)) is None


def test_local_news():
    import datetime as dt
    from email.utils import format_datetime
    day = lambda n: format_datetime(dt.datetime.now(dt.timezone.utc) - dt.timedelta(days=n))
    item = lambda t, n, u: f'<item><title>{t}</title><link>https://s.mk/{u}</link><pubDate>{day(n)}</pubDate><description>Опис</description></item>'
    xml = '<rss><channel>' + item('ФИРМА ОД СТРУМИЦА ВРАБОТУВА АГРОНОМ', 2, 1) + item('Маркет вработува касиер', 1, 2) + item('Фирма вработува агроном', 90, 3) + item('Законот за вработување е донесен', 1, 4) + '</channel></rss>'

    class W:
        def get(self, u): return xml
    ads = S.news({'sites': ['s.mk'], 'terms': ['вработува']}, W())
    assert [(a['url'][-1], a['title_agri']) for a in ads] == [('1', True), ('2', False)]


def test_farm_firms():
    assert T.farm_employer('Винарија Тиквеш АД') and T.farm_employer('Витаминка АД Прилеп') and not T.farm_employer('Лидл Северна Македонија')
    assert T.field_of('Одгледувач на канабис') == 'crops' and T.field_of('Продавачка во гарден центар') == 'crops' and T.field_of('Организатор') is None


def test_history_and_twins():
    assert T.old_call('ЈАВЕН ОГЛАС бр. 02/2018', 2026) and not T.old_call('ЈАВЕН ОГЛАС бр. 04/2026', 2026) and not T.old_call('Агроном', 2026)
    a = ad('Администратор во оддел за овошје и зеленчук', emp='')
    b = ad('Администратор во оддел за овошје и зеленчук', sid='b', url='https://b.mk/7', emp='Фирма ЛС')
    jobs, new, _ = M.update({'jobs': []}, [a, b], OK, '2026-12-22')
    assert len(jobs) == 1 and jobs[0]['also_on'][0]['url'] == 'https://b.mk/7'
