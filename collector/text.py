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
              r'|\bsemen[ae]?\b|hortikult|bastovan|cvecar|cvekj|cvekar|kanabis|cannabis|\bkonoplj|tutun|duvan\w*\b|gljivar|pecurk|sampinjon|maslink|zelenilo|park\w* zelen|garden|pcelar|navodnuv|navodnjav|irrigation|crop|agronomist|horticult'),
    ('livestock', r'stocar|zivinar|zivotinj|dobitok|krav[aeiu]\b|muznih|svinj|\bfarm(a|e|i|u|er|ata|ama|ski|sko|ske|ska)?\b|ribarst|ribnik|ovcar|govedar|kozar|pastir|cobanin|livestock'),
    ('food', r'prehran|prehramb|enolog|\bvinar|mlekar|mljekar|mlecn|klanic|mesna indust|haccp|bezbednost\w* na hran|bezbednost\w* hran|food (safety|tech)|konditor|bezalkoholn|silos'),
    ('forestry', r'sumar|forestry|forester'),
    ('machinery', r'traktorist|traktor|kombajn|zemjodelsk\w* mehaniz|poljoprivredn\w* mehaniz'),
    ('general', r'\bberb|\bberac|\bbranje\b|malin[aeu]\b|kupin|jagod|jabuk|jabolk|cresn|visnj|visna|krompir|\bbilja\b|lozj|zemjodel|poljopriv|\bagrar|\bagro|agricultur|vodostopan|melioraci|agroeko|bioplin|biogas|ruralen razvoj|ruraln|rural develop|ipard|farming'),
]
_FIELDS = [(f, re.compile(p)) for f, p in FIELDS]
_DEGREE = re.compile(r'inzenj?er|agronom|agronomist|veterinar\b|tehnolog\b|enolog|sovetnik|savetnik|strucen|strucni|sorabotnik|saradnik|menadz|manager'
                     r'|expert|ekspert|konsult|consult|profesor|docent|asistent|istrazuv|istraziv|rakovoditel|rukovodi|direktor|specijalist|specialist|adviser|advisor|officer|inspektor|diplomiran')
_MANUAL = re.compile(r'rabotnik|rabotnicka|radnik|radnic|berac|branje|cuvar|traktorist|vozac|pomosnik|pomocni|bastovan|gradinar\b|muzar|sezonsk|magacioner|cistac|prodavac|kasir')
_SEEKING = re.compile(r'\b(baram|barame|se bara) rabota\b|\btraz(im|imo) posao|potreban posao|\bposao trazi')


# Employers whose jobs are always worth a look, even when the ad never says "agriculture"
_FIRMS = re.compile(r'tikves\b|vitaminka|agroplod|magroni|zito ?(luks|vardar|skopje|marketi|polog|bitola)|(bitolska|zdravje|ideal) ?(mlekara|sipka|radovo)|vinarija|winery|stobi vin|popova kula'
                    r'|bovin\b|kamnik|dalvina|ezimit|skovin|vinojug|cekorov|agrija|\bagria|vori\b|fragaria|fruktana|konimeks|bonum|altra sad|vivaks|makprogres|dzumajlija|swisslion|sinceritas'
                    r'|nedcann|nysk|ohrid organi|replek farm|veze ?sharri|veze ?sari|gold land|jaka tabak|sokotab|tutunski kombinat|alliance one|pivara|fersped agro|agrolozar|hemomak|agrounija|magan'
                    r'|farmahem|syngenta|bayer crop|corteva|timac|\bkws\b|limagrain|zegin agro|zigot|sipka|sveti nikole agrar|crn bor|nacionalni sumi|vodostopanstvo')


def farm_employer(s):
    return bool(_FIRMS.search(latin(s)))


def field_of(s):
    # ministries carry "forestry" in their name, which says nothing about the job
    t = re.sub(r'prehra(mb|nb)en\w* (robe|stoki)|opsh?ta medicina', ' ', latin(s))
    t = re.sub(r'sumarstv\w* i vod\w+', 'agro', t)
    for name, rx in _FIELDS:
        if rx.search(t):
            return name
    return None


_SERVICE = re.compile(r'\b(vrsam|vrsime|se vrsi|prodavam|se prodava\w*|prodajem|sreduvanje|ureduvanje na|izdavam|pod naem|prekalemuvanje|vrsim)\b')


def is_offer(title):
    """Classified ads that sell something or offer a service."""
    return bool(_SERVICE.search(latin(title)))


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


def old_call(title, year):
    """'Јавен оглас бр. 02/2018' is history, whatever the page around it says."""
    years = [int(y) for y in re.findall(r'\b\d{1,3} ?[/-] ?(20\d\d)\b', title or '')]
    return bool(years) and max(years) < year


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


def short_deadline(s):
    """Public calls often say '3 работни дена од објавувањето' instead of a date."""
    m = re.search(r'(\d{1,2})\s*(?:\([^)]{1,20}\)\s*)?(rabotni|kalendarski)?\s*(den\w*|dan\w*)\s+(?:\w+\s+){0,3}(?:od|po)\s+(?:\w+\s+){0,3}(objavuvanj|objavljivanj)', latin(s))
    if not m:
        return ''
    kind = 'working days' if m[2] == 'rabotni' else 'days'
    return f'Apply quickly: the deadline is {m[1]} {kind} after the ad was published'


def any_date(s):
    m = _DATE.search(s or '')
    if m:
        return _mk(m[3], m[2], m[1])
    m = _ISO.search(s or '')
    return _mk(*m.groups()) if m else None


_MONTHS = ['jan', 'feb', 'mar', 'apr', 'ma[jy]', 'j[uv]n', 'j[uv]l', 'avg|aug', 'sep', 'o[kc]t', 'no[ev]', 'de[kc]']
_WORD = re.compile(r'\b(?:(\d{1,2})\.? ?(%s)\w*|(%s)\w* (\d{1,2}))\b[.,]?(?: (20\d\d)\b)?' % (('|'.join(_MONTHS),) * 2))


def posted_in(s, today, not_after=None):
    """When an ad was placed: '15 јан. 2022', 'Jan 15 03:16', 'пред 2 дена', 'pre 6 meseci'. Dates with a year win.
    Without a year the latest possible one is taken, so the result is never older than the truth."""
    now, t = dt.date.fromisoformat(today), latin(s)
    found = []
    for m in _WORD.finditer(t):
        d, name, y = int(m[1] or m[4]), m[2] or m[3], m[5]
        month = next(i for i, p in enumerate(_MONTHS, 1) if re.fullmatch(p, name))
        top = dt.date.fromisoformat(not_after) if not_after else now
        iso = _mk(y or top.year, month, d)
        if iso and not y and iso > top.isoformat():
            iso = _mk(top.year - 1, month, d)
        if iso and iso <= today:
            found.append((bool(y), iso))
    if found:
        return max(found, key=lambda f: f[0])[1]
    m = re.search(r'\b(?:pred|pre) (\d+) (dana?|den\w*|nedel\w*|mesec\w*|godin\w*|cas\w*|sat\w*|min\w*)', t)
    if m:
        unit = {'d': 1, 'n': 7, 'g': 365}.get(m[2][0], 30 if m[2].startswith('mes') else 0)
        return (now - dt.timedelta(days=int(m[1]) * unit)).isoformat()
    return today if re.search(r'\b(denes|danas|juce|vcera)\b', t) else None


TOWNS = {
    'MK': 'Скопје,Битола,Куманово,Прилеп,Тетово,Велес,Штип,Охрид,Гостивар,Струмица,Кавадарци,Кочани,Кичево,Струга,Радовиш,Гевгелија,Дебар,'
          'Свети Николе,Неготино,Делчево,Виница,Ресен,Пробиштип,Берово,Кратово,Крушево,Валандово,Пехчево,Дојран,Крива Паланка,Демир Капија,'
          'Македонски Брод,Демир Хисар',
    'RS': 'Beograd,Novi Sad,Niš,Kragujevac,Subotica,Zrenjanin,Pančevo,Čačak,Kraljevo,Smederevo,Leskovac,Valjevo,Kruševac,Vranje,Šabac,Užice,'
          'Sombor,Požarevac,Pirot,Zaječar,Kikinda,Jagodina,Vršac,Bor,Prokuplje,Loznica,Ruma,Inđija,Vrbas,Bečej,Aranđelovac,Kula,Temerin,Senta,'
          'Apatin,Šid,Ub,Arilje,Ivanjica,Novi Pazar,Sremska Mitrovica,Bačka Palanka,Bačka Topola,Stara Pazova,Gornji Milanovac,Bela Crkva',
}


def _towns(c):
    return [(n, re.compile(r'\b' + latin(n) + r'\b')) for n in TOWNS[c].split(',')]


_TOWN = {c: _towns(c) for c in TOWNS}


def town_in(s, country):
    """First known town named in a short text."""
    t = latin(s)
    hits = [(m.start(), n) for n, rx in _TOWN.get(country, []) if (m := rx.search(t))]
    return min(hits)[1] if hits else ''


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
