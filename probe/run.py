import re, sys, os, concurrent.futures as cf
from urllib.parse import urljoin, urlsplit, unquote
sys.path.insert(0,'.')
os.environ['REQUEST_DELAY']='1.5'
from collector.web import Web
from collector import text as T
from bs4 import BeautifulSoup
JOB=re.compile(r'oglas|vrabot|rabotn|konkurs|vacanc|\bjobs?\b|karier|career|povik|se bara|potreb')
def one(u):
    w=Web(); w.s.trust_env=True
    try:
        orig=w.s.get
        w.s.get=lambda url,timeout=0,**k: orig(url,timeout=15,**k)
        h=w.get(u)
    except Exception as e:
        return u,'XX',str(e)[:70].replace('\n',' '),[]
    if 'One moment, please' in h[:3000]: return u,'XX','anti-bot page',[]
    if h.lstrip()[:200].lower().startswith('<?xml') or '<rss' in h[:600]:
        its=BeautifulSoup(h,'xml').find_all(['item','entry'])
        return u,'FEED',len(its),[(T.clean((i.find('pubDate') or i.find('title')).get_text(),16),T.clean(i.find('title').get_text(),80)) for i in its[:10]]
    s=BeautifulSoup(h,'lxml'); out={}
    if 'agricultural-specialist' in u: return u,'OK',T.clean(s.get_text(' '),3500),[]
    for a in s.find_all('a',href=True):
        l=urljoin(u,a['href']); t=T.clean(a.get_text(' '),70)
        if l.startswith('http') and t: out.setdefault(l,t)
    return u,'OK',f'{len(out)} joblinks, {len(s.find_all("a"))} links, "{T.clean(s.title.get_text() if s.title else "",50)}"',list(out.items())[:int(os.getenv('N','95'))]
urls=[l.split()[0] for l in open('probe/urls.txt') if l.strip() and l[0]!='#']
with cf.ThreadPoolExecutor(16) as ex:
    for u,s,i,l in ex.map(one,urls):
        print(f'## {s} {u} :: {i}')
        for x,t in l: print('    ',unquote(x)[:150],'|',t)
