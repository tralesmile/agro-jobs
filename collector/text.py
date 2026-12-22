"""Text helpers: transliteration, dates, agriculture keywords."""
import datetime as dt
import re
import unicodedata

_MAP = {'а':'a','б':'b','в':'v','г':'g','д':'d','ѓ':'gj','ђ':'dj','е':'e','ж':'z','з':'z','ѕ':'dz','и':'i',
        'ј':'j','к':'k','л':'l','љ':'lj','м':'m','н':'n','њ':'nj','о':'o','п':'p','р':'r','с':'s','т':'t',
        'ќ':'kj','ћ':'c','у':'u','ф':'f','х':'h','ц':'c','ч':'c','џ':'dz','ш':'s','ы':'i','й':'j','đ':'dj'}


def latin(s):
    """Lower-case Latin without accents, so one keyword covers every script."""
    s = unicodedata.normalize('NFC', s or '').lower()
    s = ''.join(_MAP.get(c, c) for c in s)
    s = unicodedata.normalize('NFD', s)
    return ''.join(c for c in s if not unicodedata.combining(c))


# field -> patterns, tested in order; the first hit decides the field
FIELDS = [
    ('vet', r'veterin'),
    ('crops', r'agronom|zastit\w* (na )?(rasten|bilj)|fitosanit|fitofarm|pesticid|agrohem|djubriv|gjubriv|ratar|poledel'
              r'|vocar|ovost|povrt|gradinar|lozar|vinograd|plasten|staklenic|oranzer|rasad|sadnic|semenar|semensk'
              r'|\bsemen[ae]?\b|hortikult|bastovan|cvecar|cvekj|cvekar|pcelar|navodnuv|navodnjav|irrigation|crop|agronomist|horticult'),
    ('livestock', r'stocar|zivinar|zivotinj|dobitok|krav[aeiu]\b|muznih|svinj|\bfarm(a|e|i|u|er|ata|ama|ski|sko|ske|ska)?\b|ribarst|livestock'),
    ('food', r'prehran|prehramb|enolog|vinar|mlekar|mljekar|mlecn|klanic|mesna indust|haccp|bezbednost\w* na hran|bezbednost\w* hran|food (safety|tech)|konditor|bezalkoholn|silos'),
    ('forestry', r'sumar|forestry|forester'),
    ('machinery', r'traktorist|traktor|kombajn|zemjodelsk\w* mehaniz|poljoprivredn\w* mehaniz'),
    ('general', r'zemjodel|poljopriv|\bagrar|\bagro|agricultur|ruralen razvoj|ruraln|rural develop|ipard|farming'),
]
_FIELDS = [(f, re.compile(p)) for f, p in FIELDS]
_DEGREE = re.compile(r'inzenj?er|agronom|agronomist|veterinar\b|tehnolog\b|enolog|sovetnik|savetnik|strucen|strucni|sorabotnik|saradnik|menadz|manager'
                     r'|expert|ekspert|konsult|consult|profesor|docent|asistent|istrazuv|istraziv|rakovoditel|rukovodi|direktor|specijalist|specialist|adviser|advisor|officer|inspektor|diplomiran')
_MANUAL = re.compile(r'rabotnik|rabotnicka|radnik|radnic|berac|branje|cuvar|traktorist|vozac|pomosnik|pomocni|bastovan|gradinar\b|muzar|sezonsk|magacioner|cistac|prodavac|kasir')
_SEEKING = re.compile(r'\b(baram|barame|se bara) rabota\b|\btraz(im|imo) posao|potreban posao|\bposao trazi')


def field_of(s):
    # ministries carry "forestry" in their name, which says nothing about the job
    t = re.sub(r'sumarstv\w* i vod\w+', 'agro', latin(s))
    for name, rx in _FIELDS:
        if rx.search(t):
            return name
    return None


def level_of(title):
    t = latin(title)
    if _MANUAL.search(t):
        return 'manual'
    if re.search(r'tehnicar|technician', t):
        return 'technical'
    return 'degree' if _DEGREE.search(t) else 'unknown'


def is_seeking(s):
    """Classified ads by people who look for work, not employers."""
    return bool(_SEEKING.search(latin(s)))


_DATE = re.compile(r'\b(\d{1,2})[./-]\s?(\d{1,2})[./-]\s?(20\d\d)\b')
_ISO = re.compile(r'\b(20\d\d)-(\d\d)-(\d\d)')
_DEADLINE = re.compile(r'(aktiven do|validen do|rok( za)?|istice|istece|deadline|closing date|apply by|validthrough|konkurs do|do:)', re.I)


def _mk(y, m, d):
    try:
        return dt.date(int(y), int(m), int(d)).isoformat()
    except ValueError:
        return None


def deadline_in(s):
    """First date that follows a deadline word, else None."""
    t = latin(s)
    for m in _DEADLINE.finditer(t):
        chunk = t[m.end():m.end() + 60]
        d, i = _DATE.search(chunk), _ISO.search(chunk)
        if d and (not i or d.start() < i.start()):
            return _mk(d[3], d[2], d[1])
        if i:
            return _mk(*i.groups())
    return None


def any_date(s):
    m = _DATE.search(s or '')
    if m:
        return _mk(m[3], m[2], m[1])
    m = _ISO.search(s or '')
    return _mk(*m.groups()) if m else None


def clean(s, n=None):
    s = re.sub(r'\s+', ' ', s or '').strip(' \t\n-|·,')
    return s if not n or len(s) <= n else s[:n - 1].rstrip() + '…'


def no_contacts(s):
    """The site is public: never republish people's phones and e-mails."""
    s = re.sub(r'[\w.+-]+@[\w-]+\.[\w.-]+', '', s or '')
    return clean(re.sub(r'(?<!\d)(?:\+?\d[\d\s/().-]{7,}\d)(?!\d)', lambda m: m[0] if _DATE.search(m[0]) else '', s))


def public_employer(s):
    s = no_contacts(s)
    if re.match(r'individualen (zemjodelec|rabotodavac)', latin(s)):
        return 'Индивидуален земјоделец'      # a private person's name
    return clean(s, 110)
