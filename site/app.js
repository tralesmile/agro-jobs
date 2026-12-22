'use strict';
const $ = s => document.querySelector(s), $$ = s => [...document.querySelectorAll(s)];
const FIELD = {crops: 'Crops and plants', livestock: 'Livestock', vet: 'Veterinary', food: 'Food and wine', forestry: 'Forestry', machinery: 'Farm machinery', general: 'Agriculture, general'};
const LAND = {MK: 'Macedonia', RS: 'Serbia'};
const DAY = 864e5;
const now = new Date(); const today = Date.UTC(now.getFullYear(), now.getMonth(), now.getDate());
const ms = iso => Date.parse(iso + 'T00:00:00Z');
const nice = (t, o = {day: 'numeric', month: 'short'}) => new Date(t).toLocaleDateString('en-GB', {...o, timeZone: 'UTC'});

// saved / applied / hidden marks and filters stay in this browser only
const store = {
  get(k, d) { try { return JSON.parse(localStorage.getItem('agro.' + k)) ?? d; } catch { return d; } },
  set(k, v) { try { localStorage.setItem('agro.' + k, JSON.stringify(v)); } catch { /* private mode */ } },
};
let marks = store.get('marks', {}), view = 'open', data = {jobs: [], sources: [], by_hand: []}, openRows = new Set();

// same idea as the collector: search in one script, find ads in both
const MAP = {а:'a',б:'b',в:'v',г:'g',д:'d',ѓ:'gj',ђ:'dj',е:'e',ж:'z',з:'z',ѕ:'dz',и:'i',ј:'j',к:'k',л:'l',љ:'lj',м:'m',н:'n',њ:'nj',о:'o',п:'p',р:'r',с:'s',т:'t',ќ:'kj',ћ:'c',у:'u',ф:'f',х:'h',ц:'c',ч:'c',џ:'dz',ш:'s',đ:'dj'};
const latin = s => [...(s || '').normalize('NFC').toLowerCase()].map(c => MAP[c] ?? c).join('').normalize('NFD').replace(/[\u0300-\u036f]/g, '');

function el(tag, props = {}, ...kids) {
  const n = Object.assign(document.createElement(tag), props);
  n.append(...kids.filter(k => k !== null && k !== undefined && k !== ''));
  return n;
}
const web = u => /^https?:\/\//.test(u || '') ? u : '#';
const ext = (text, url, cls = '') => el('a', {href: web(url), target: '_blank', rel: 'noopener noreferrer', className: cls}, text);
const place = j => [j.city, LAND[j.country]].filter(Boolean).join(', ');

function inView(j) {
  const m = marks[j.id];
  if (view === 'saved' || view === 'applied' || view === 'hidden') return m === view;
  return j.status === view && m !== 'hidden';
}
const picked = name => $$(`input[name=${name}]:checked`).map(i => i.value);
function matches(j, skipField) {
  const words = latin($('#q').value).split(/\s+/).filter(Boolean), c = picked('country'), l = picked('level'), f = picked('field');
  return words.every(w => j._text.includes(w)) && (!c.length || c.includes(j.country)) && (!l.length || l.includes(j.level))
    && (skipField || !f.length || f.includes(j.field)) && (!$('#city').value || j.city === $('#city').value)
    && (!$('#source').value || j.source_name === $('#source').value || j.also_on.some(a => a.name === $('#source').value))
    && (j.fit ?? 0) >= +$('#fit').value
    && (!$('#fresh').checked || today - ms(j.first_seen) <= 3 * DAY)
    && (!$('#soon').checked || (j.deadline && ms(j.deadline) >= today && ms(j.deadline) - today <= 7 * DAY))
    && (!$('#public').checked || j.public);
}
const SORT = {
  deadline: (a, b) => (a.deadline || '9').localeCompare(b.deadline || '9'),
  new: (a, b) => b.first_seen.localeCompare(a.first_seen),
  fit: (a, b) => (b.fit ?? -1) - (a.fit ?? -1),
};

// calendar: 2 weeks back, 8 weeks ahead
const FROM = today - 14 * DAY, TO = today + 56 * DAY, pct = t => (Math.min(Math.max(t, FROM), TO) - FROM) / (TO - FROM) * 100;
const monday = FROM + ((8 - new Date(FROM).getUTCDay()) % 7) * DAY;

function due(j) {
  if (j.status === 'closed') return 'Closed ' + nice(ms(j.closed_on || j.deadline));
  if (!j.deadline) return (j.hint || '').startsWith('Apply quickly') ? 'Short deadline, see details' : 'No deadline given';
  const d = Math.round((ms(j.deadline) - today) / DAY);
  return d < 0 ? 'Deadline passed ' + nice(ms(j.deadline)) : d === 0 ? 'Last day today' : d === 1 ? 'Closes tomorrow' : d <= 14 ? `${d} days left, until ${nice(ms(j.deadline))}` : 'Until ' + nice(ms(j.deadline));
}

function mark(j, m, title) {
  const on = marks[j.id] === m;
  const b = el('button', {type: 'button'}, on ? title[1] : title[0]);
  b.setAttribute('aria-pressed', on);
  b.onclick = () => { on ? delete marks[j.id] : marks[j.id] = m; store.set('marks', marks); draw(); $('#count').focus?.(); };
  return b;
}

function row(j) {
  const days = j.deadline ? (ms(j.deadline) - today) / DAY : null;
  const li = el('li', {className: 'job' + (j.status === 'closed' ? ' closed' : (days !== null && days <= 3) || (j.hint || '').startsWith('Apply quickly') ? ' soon' : '')});
  const h = el('h3', {lang: j.country === 'RS' ? 'sr' : 'mk'}, ext(j.title, j.url));
  if (j.status === 'open' && today - ms(j.first_seen) <= DAY) h.append(el('span', {className: 'new', lang: 'en'}, 'New'));
  const who = el('p', {}, [j.employer, place(j)].filter(Boolean).join(', '));
  const kind = el('p', {}, FIELD[j.field] + (j.fit !== null ? `. ${j.fit}% match` : ''));
  const time = el('div', {className: 'time'});
  const a = pct(ms(j.first_seen)), z = pct(ms(j.deadline || j.closed_on || new Date(TO).toISOString().slice(0, 10)));
  const bar = el('div', {className: 'span' + (!j.deadline && j.status === 'open' ? ' open-end' : '')});
  bar.style.cssText = `left:${a}%;width:${Math.max(z - a, 0)}%`;
  time.append(bar, el('div', {className: 'due'}, due(j)));
  const more = el('details', {className: 'more', open: openRows.has(j.id)}, el('summary', {}, 'Details'));
  more.ontoggle = () => more.open ? openRows.add(j.id) : openRows.delete(j.id);
  const inside = el('div', {className: 'in'});
  if (j.summary) inside.append(el('p', {}, j.summary));
  if (j.hint) inside.append(el('p', {}, j.hint + '.'));
  const src = el('p', {}, 'Found on ', ext(j.source_name, j.url));
  j.also_on.forEach(o => src.append(', ', ext(o.name, o.url)));
  src.append(`, first seen ${nice(ms(j.first_seen))}.`);
  inside.append(src, el('div', {className: 'acts'}, ext('Open the ad', j.url, 'go'), mark(j, 'saved', ['Save', 'Remove from saved']), mark(j, 'applied', ['I applied', 'Not applied']), mark(j, 'hidden', ['Hide', 'Show again'])));
  more.append(inside);
  li.append(el('div', {className: 'row'}, el('div', {className: 'what'}, h, who, kind), time), more);
  return li;
}

function draw() {
  const base = data.jobs.filter(inView), jobs = base.filter(j => matches(j)).sort((a, b) => SORT[$('#sort').value](a, b) || SORT.deadline(a, b));
  $('#list').replaceChildren(...jobs.map(row));
  $('#scale').hidden = !jobs.length;
  $$('.empty').forEach(n => n.remove());
  if (!jobs.length) {
    const why = !base.length ? {open: 'No open ads yet. They appear after the first daily run.', saved: 'Nothing saved yet. Open an ad\'s details and choose Save.', applied: 'No applications marked yet. Open an ad\'s details and choose I applied.', closed: 'No closed ads yet.', hidden: 'No hidden ads.'}[view] : 'No ads match these filters. Clear some of them to see more.';
    $('#list').after(el('p', {className: 'empty'}, why));
  }
  $('#count').textContent = jobs.length === base.length ? `${jobs.length} ad${jobs.length === 1 ? '' : 's'}` : `${jobs.length} of ${base.length} ads`;
  $$('.views button').forEach(b => b.setAttribute('aria-pressed', b.dataset.view === view));
  $$('input[name=field]').forEach(i => { i.parentNode.querySelector('small').textContent = base.filter(j => j.field === i.value && matches(j, true)).length; });
  store.set('filters', {q: $('#q').value, on: $$('#form input:checked').map(i => i.id || i.name + '=' + i.value), city: $('#city').value, source: $('#source').value, fit: $('#fit').value, sort: $('#sort').value});
}

function scale() {
  const root = document.documentElement.style, w = 7 * DAY / (TO - FROM) * 100;
  root.setProperty('--now', pct(today) + '%');
  const t = el('div', {className: 'ticks'}, Object.assign(el('span', {className: 'now'}, 'Today'), {style: `left:${pct(today)}%`}));
  for (let d = monday; d < TO - 6 * DAY; d += 14 * DAY) if (Math.abs(d - today) > 8 * DAY) t.append(Object.assign(el('span', {}, nice(d)), {style: `left:${pct(d)}%`}));
  $('#scale').append(t);
  const fit = () => { const n = $('.time') || $('.ticks'), px = n ? n.clientWidth : 0; root.setProperty('--week', px * w / 100 + 'px'); root.setProperty('--shift', px * pct(monday) / 100 + 'px'); };
  new ResizeObserver(fit).observe($('main')); return fit;
}

function options(sel, all, values) { sel.replaceChildren(el('option', {value: ''}, all), ...[...new Set(values)].filter(Boolean).sort((a, b) => a.localeCompare(b)).map(v => el('option', {value: v}, v))); }

async function start() {
  if (matchMedia('(max-width:860px)').matches) $('#filters').open = false;
  try {
    const r = await fetch('data/jobs.json', {cache: 'no-cache'});
    if (!r.ok) throw new Error(r.status);
    data = await r.json();
  } catch {
    $('#lead').textContent = 'The list of ads could not be loaded. Reload the page, or check the last run under Actions on GitHub.';
    return;
  }
  data.jobs.forEach(j => {
    if (j.status === 'open' && j.deadline && ms(j.deadline) < today) { j.status = 'closed'; j.closed_on = j.deadline; }
    j._text = latin([j.title, j.employer, j.city, LAND[j.country], j.source_name, j.summary, FIELD[j.field]].join(' '));
  });
  const open = data.jobs.filter(j => j.status === 'open'), soon = open.filter(j => j.deadline && ms(j.deadline) - today <= 7 * DAY).length;
  $('#lead').textContent = `${open.length} open ads, ${soon} of them closing within a week. Last checked ${new Date(data.updated).toLocaleString('en-GB', {day: 'numeric', month: 'long', hour: '2-digit', minute: '2-digit'})}.`;
  $('#fields').append(...Object.entries(FIELD).map(([v, t]) => el('label', {className: 'tick'}, el('input', {type: 'checkbox', name: 'field', value: v}), t, el('small'))));
  options($('#city'), 'All towns', data.jobs.map(j => j.city));
  options($('#source'), 'All sources', data.jobs.flatMap(j => [j.source_name, ...j.also_on.map(a => a.name)]));
  const s = store.get('filters', null);
  if (s) {
    $('#q').value = s.q || '';
    for (const k of ['city', 'source', 'fit', 'sort']) { $('#' + k).value = s[k] ?? ''; if ($('#' + k).selectedIndex < 0) $('#' + k).selectedIndex = 0; }
    $$('#form input[type=checkbox]').forEach(i => { i.checked = (s.on || []).includes(i.id || i.name + '=' + i.value); });
  }
  const fit = scale();
  $('#form').oninput = $('#sort').oninput = () => { draw(); fit(); };
  $('#form').onsubmit = e => e.preventDefault();
  $('#clear').onclick = () => { $('#form').reset(); draw(); fit(); };
  $$('.views button').forEach(b => { b.onclick = () => { view = b.dataset.view; draw(); fit(); }; });
  $('#byhand').append(...data.by_hand.map(b => el('li', {}, ext(`${b.name}, ${LAND[b.country]}`, b.url))));
  const SAY = {ok: 'Read', empty: 'Read, nothing found', refused: 'Not allowed', error: 'Problem', waiting: 'Not run yet'};
  $('#sources tbody').append(...data.sources.map(h => el('tr', {}, el('td', {}, h.url ? ext(h.name, h.url) : h.name),
    el('td', {className: h.status === 'refused' || h.status === 'error' ? 'bad' : ''}, SAY[h.status] + (h.note && h.status !== 'empty' ? ': ' + h.note : '')), el('td', {}, String(h.seen)), el('td', {}, String(h.kept)))));
  draw(); fit();
}
start();
