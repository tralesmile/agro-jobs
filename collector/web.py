"""Polite fetching: obeys robots.txt, waits between requests, never works around a refusal."""
import os
import time
from urllib.parse import urlsplit, quote

import requests
from protego import Protego

REPO = os.getenv('GITHUB_REPOSITORY', '')
UA = 'AgroJobsBot/1.0 (personal job search%s)' % (f'; +https://github.com/{REPO}' if REPO else '')
DELAY = float(os.getenv('REQUEST_DELAY', '2'))


class Refused(Exception):
    """The site does not want to be read by a program."""


class Web:
    def __init__(self):
        self.s = requests.Session()
        self.s.headers.update({'User-Agent': UA, 'Accept-Language': 'mk,sr;q=0.9,en;q=0.7'})
        self.robots, self.last = {}, {}
        self._pw = self._browser = None

    def _wait(self, host):
        gap = time.time() - self.last.get(host, 0)
        if gap < DELAY:
            time.sleep(DELAY - gap)
        self.last[host] = time.time()

    def check(self, url):
        p = urlsplit(url)
        root = f'{p.scheme}://{p.netloc}'
        if root not in self.robots:
            self._wait(p.netloc)
            try:
                r = self.s.get(root + '/robots.txt', timeout=30)
                if r.status_code >= 500:
                    raise Refused('robots.txt is unavailable')
                self.robots[root] = Protego.parse(r.text if r.ok else '')
            except requests.RequestException as e:
                raise RuntimeError(f'site unreachable ({type(e).__name__})')
        if not self.robots[root].can_fetch(quote(url, safe=':/?&=%#+,;@~!$\'()*'), 'AgroJobsBot'):
            raise Refused('robots.txt does not allow this page')

    @staticmethod
    def _judge(status, body):
        if status in (401, 403, 429) or 'Attention Required! | Cloudflare' in body[:3000] or 'Just a moment...' in body[:3000]:
            raise Refused(f'the site refuses automated visits (HTTP {status})')
        if 'One moment, please' in body[:3000]:
            raise Refused('the site shows a robot check')
        if status >= 400:
            raise RuntimeError(f'HTTP {status}')

    def get(self, url, binary=False):
        self.check(url)
        self._wait(urlsplit(url).netloc)
        r = self.s.get(url, timeout=60 if binary else 40)
        self._judge(r.status_code, '' if binary else r.text)
        return r.content if binary else r.text

    def page(self, url):
        """Open a page in a real browser (only for sites drawn by JavaScript)."""
        self.check(url)
        if not self._browser:
            from playwright.sync_api import sync_playwright
            self._pw = sync_playwright().start()
            self._browser = self._pw.chromium.launch()
            # Older sites switch their scripts off for unknown browsers, so name the engine and the bot (as Googlebot does)
            self._ua = f'Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/{self._browser.version} Safari/537.36 {UA}'
        self._wait(urlsplit(url).netloc)
        pg = self._browser.new_page(user_agent=self._ua, locale='mk-MK')
        try:
            resp = pg.goto(url, timeout=60000, wait_until='domcontentloaded')
            pg.wait_for_timeout(4000)
            self._judge(resp.status if resp else 200, pg.content())
        except Exception:
            pg.close()
            raise
        return pg

    def rendered(self, url):
        pg = self.page(url)
        try:
            for _ in range(8):                      # lists that load more while scrolling
                pg.mouse.wheel(0, 6000)
                pg.wait_for_timeout(700)
            return pg.content()
        finally:
            pg.close()

    def close(self):
        if self._browser:
            self._browser.close()
            self._pw.stop()
