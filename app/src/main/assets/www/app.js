'use strict';
const API = 'https://gokiqaulbtryavuxuzmz.supabase.co/functions/v1/word-gap';
const KEY = 'eyJhbGciOiJIUzI1NiIsInR5cCI6IkpXVCJ9.eyJpc3MiOiJzdXBhYmFzZSIsInJlZiI6Imdva2lxYXVsYnRyeWF2dXh1em16Iiwicm9sZSI6ImFub24iLCJpYXQiOjE3OTgzODYzODUsImV4cCI6MjExMzk2MjM4NX0.C5-vnEDkun2MkNfq9S8j39Y2knNnRGwpnhTvrvVlF3I';
const DAY = 864e5, STEPS = [1, 3, 7, 16, 35, 90, 180];
const COLORS = ['sand', 'teal', 'sun', 'coral', 'leaf'];
const $ = s => document.querySelector(s);
const esc = s => String(s).replace(/[&<>"]/g, c => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;' }[c]));
const icon = n => `<svg><use href="#i-${n}"/></svg>`;

/* ---------- memory on this device ---------- */
const load = (k, d) => { try { return JSON.parse(localStorage.getItem(k)) ?? d; } catch { return d; } };
const S = { saved: load('saved', {}), known: load('known', {}), history: load('history', []), gaps: load('gaps', {}) };
const store = k => { try { localStorage.setItem(k, JSON.stringify(S[k])); } catch (e) { console.warn(e); } };
const recent = new Set(S.history.slice(0, 3000).map(h => h[0]));
function remember(w) {
  S.history = [[w, Date.now()], ...S.history.filter(h => h[0] !== w)].slice(0, 5000);
  recent.add(w); store('history');
}

/* ---------- dictionary ---------- */
let words = [], zipf = [], pool = [], lower = [], known = new Map(), forms = new Map();
async function loadIndex() {
  const text = await (await fetch('../dict/index.txt')).text();
  for (const line of text.split('\n')) {
    if (!line) continue;
    const [w, z, c, f] = line.split('\t'), i = words.length;
    words.push(w); zipf.push(+z); lower.push(w.toLowerCase()); known.set(w, i);
    if (c) pool.push(w);
    if (f) for (const x of f.split(' ')) if (!forms.has(x)) forms.set(x, w);
  }
}
function shard(w) {
  let h = 2166136261;
  for (const b of new TextEncoder().encode(w)) h = Math.imul(h ^ b, 16777619) >>> 0;
  return h % 256;
}
const shards = new Map();
function entry(w) {
  const n = shard(w);
  if (!shards.has(n)) {
    if (shards.size > 40) shards.delete(shards.keys().next().value);
    shards.set(n, fetch(`../dict/${n}.json`).then(r => r.json()));
  }
  return shards.get(n).then(s => s[w]);
}
/* Missing example? Ask once and keep it, for as long as the meaning it was written for stays the same. */
const asking = new Map();
const kept = (w, d) => S.gaps[w]?.m === d.m[0][1] ? S.gaps[w] : null;
function gap(w, d) {
  if (kept(w, d)) return Promise.resolve(S.gaps[w]);
  if (!navigator.onLine) return Promise.resolve(null);
  if (!asking.has(w)) asking.set(w, fetch(API, {
    method: 'POST', headers: { 'Content-Type': 'application/json', Authorization: 'Bearer ' + KEY },
    body: JSON.stringify({ word: w }), signal: AbortSignal.timeout(20000),
  }).then(r => r.ok ? r.json() : null).then(g => { if (g?.example) { S.gaps[w] = g = { example: g.example, ipa: g.ipa, m: d.m[0][1] }; store('gaps'); return g; } return null; })
    .catch(() => null).finally(() => asking.delete(w)));
  return asking.get(w);
}

/* ---------- pieces ---------- */
const stem = w => w.toLowerCase().slice(0, Math.max(3, w.length - 2)).replace(/[.*+?^${}()|[\]\\]/g, '\\$&');
const eg = (x, w) => `<p class="eg">${esc(x).replace(new RegExp(`\\b${stem(w)}[\\w-]*`, 'i'), '<b>$&</b>')}</p>`;
const shim = '<div class="shim"><i></i><i></i></div>';
const ipa = p => p ? `/${esc(p)}/` : '';
function say(w) {
  if (window.Native) return Native.speak(w);
  if (window.speechSynthesis) { const u = new SpeechSynthesisUtterance(w); u.lang = 'en-GB'; speechSynthesis.speak(u); }
}
function toast(text, undo) {
  const t = $('#toast'); t.firstElementChild.textContent = text; t.classList.add('show');
  t.lastElementChild.onclick = () => { t.classList.remove('show'); undo(); };
  clearTimeout(toast.t); toast.t = setTimeout(() => t.classList.remove('show'), 3500);
}
function toggleSave(w) {
  if (S.saved[w]) { const old = S.saved[w]; delete S.saved[w]; toast(w, () => { S.saved[w] = old; store('saved'); paint(); }); }
  else S.saved[w] = { t: Date.now(), box: 0, due: Date.now() + DAY };
  store('saved'); paint();
}
const dueWords = () => Object.keys(S.saved).filter(w => S.saved[w].due <= Date.now() && known.has(w)).sort((a, b) => S.saved[a].due - S.saved[b].due);

/* ---------- random feed ---------- */
const trail = []; let at = -1, tint = 0, drawn = 0; const cards = new Map();
function pick() {
  if (++drawn % 6 === 0) { const d = dueWords().find(w => !trail.slice(-12).includes(w)); if (d) return d; }
  let w;
  for (let i = 0; i < 400; i++) {
    w = pool[Math.random() * pool.length | 0];
    if (!S.known[w] && !S.saved[w] && !recent.has(w) && !trail.includes(w)) break;
  }
  return w;
}
function card(i) {
  if (i < 0) return null;
  while (trail.length <= i) trail.push(pick());
  if (cards.has(i)) return cards.get(i);
  const w = trail[i], el = document.createElement('article');
  el.className = 'card'; el.style.background = `var(--${COLORS[i % COLORS.length]})`;
  el.innerHTML = `<h1>${esc(w)}</h1><p class="from" hidden></p><button class="ipa">${icon('sound')}<span></span></button><div class="senses"></div>`;
  el.querySelector('.ipa').onclick = e => { e.stopPropagation(); say(w); };
  cards.set(i, el);
  el.ready = entry(w).then(d => {
    const g = kept(w, d); el.data = d;
    el.querySelector('.ipa span').innerHTML = ipa(d.p || g?.ipa);
    el.querySelector('.senses').innerHTML = blocks(d, w, g);
    const from = el.querySelector('.from'); from.hidden = !d.o; from.textContent = d.o ? 'from ' + d.o : '';
    el.classList.toggle('many', (d.k || [0]).length > 1);
    el.need = !(d.m[0][2][0] || g);
    fit(el);
  });
  return el;
}
/* One block per word type, all the same size: noun, verb... each with its own meaning and example. */
function blocks(d, w, g) {
  let pos = null;
  return (d.k || [0]).map((k, i) => {
    const [p, t, ex] = d.m[k], same = p === pos; pos = p;
    const x = i ? ex[0] : ex[0] || g?.example;
    return `<div class="sense${same ? ' same' : ''}"><p class="def">${same ? '' : `<span class="pos">${p}</span> `}${esc(t)}</p>` +
      (i ? (x && !same ? eg(x, w) : '') : `<div class="gap">${x ? eg(x, w) : ''}</div>`) + '</div>';
  }).join('');
}
/* A word never breaks across lines: shrink it until its longest part fits the space it really has. */
function whole(h) {
  if (!h?.isConnected) return;
  h.style.fontSize = '';
  let px = parseFloat(getComputedStyle(h).fontSize);
  for (let i = 0; i < 6 && px > 14 && h.scrollWidth > h.clientWidth; i++) h.style.fontSize = (px = Math.max(14, Math.floor(px * h.clientWidth / h.scrollWidth))) + 'px';
}
function entryFits() {
  whole($('#entry h2'));
  const head = $('#entry .head'); if (!head) return;
  head.classList.remove('tight');
  const p = head.querySelector('span'); if (p.scrollWidth > p.clientWidth) head.classList.add('tight');   // sound on its own line
}
/* Small screen or long text: first drop second meanings of a type, then extra examples, then the last type. */
function fit(el) {
  if (!el.isConnected) return;
  whole(el.firstChild);
  const last = q => [...el.querySelectorAll(q)].pop();
  while (el.firstChild.offsetTop < 24) {
    const x = last('.sense.same') || last('.sense:not(:first-child) .eg') || (el.querySelector('.sense + .sense') && last('.eg')) || last('.sense:not(:first-child)');
    if (!x) break; x.remove();
  }
}
function place(dy = 0, ms = 0) {
  const h = $('#feed').clientHeight, keep = new Set();
  for (const k of [-1, 0, 1]) {
    const el = card(at + k); if (!el) continue;
    keep.add(at + k);
    if (!el.isConnected) { $('#feed').append(el); fit(el); }
    el.style.transition = ms ? `transform ${ms}ms cubic-bezier(.2,.8,.2,1)` : 'none';
    el.style.transform = `translateY(${k * h + dy}px)`;
  }
  for (const [i, el] of cards) if (!keep.has(i)) { el.remove(); cards.delete(i); }
}
function show(i) {
  if (i < 0) return place(0, 260);
  card(i); at = i; place(0, 300);
  const w = trail[i], el = cards.get(i);
  remember(w); paint();
  if (wide()) openEntry(w);
  clearTimeout(show.t);
  show.t = setTimeout(() => el.ready.then(async () => {      // only ask if the word is really being read
    if (!el.need || trail[at] !== w) return;
    const box = el.querySelector('.gap');
    if (navigator.onLine) box.innerHTML = shim;
    const g = await gap(w, el.data);
    box.innerHTML = g ? eg(g.example, w) : '';
    fit(el);
    if (g) { el.need = false; box.firstChild.classList.add('fade'); const p = el.querySelector('.ipa span'); if (!p.textContent) p.innerHTML = ipa(g.ipa); }
  }), 350);
}
function drag() {
  const f = $('#feed'); let y0 = null, x0, dy = 0, t0, target;
  f.onpointerdown = e => { if (at < 0) return; y0 = e.clientY; x0 = e.clientX; dy = 0; t0 = e.timeStamp; target = e.target; };
  f.onpointermove = e => {
    if (y0 === null || held) return; dy = e.clientY - y0;
    if (Math.abs(dy) > 8 && !f.hasPointerCapture(e.pointerId)) f.setPointerCapture(e.pointerId);
    if (Math.abs(dy) > 8) place(at === 0 && dy > 0 ? dy / 3 : dy);
  };
  const up = e => {
    if (y0 === null) return; y0 = null;
    if (held) return place(0, 200);
    const v = dy / Math.max(1, e.timeStamp - t0);
    if (Math.abs(dy) < 8) { if (e.type === 'pointerup' && !target.closest('.ipa')) openEntry(trail[at]); return; }
    if (dy < -f.clientHeight * .18 || v < -.45) show(at + 1);
    else if (at > 0 && (dy > f.clientHeight * .18 || v > .45)) show(at - 1);
    else place(0, 220);
  };
  f.onpointerup = f.onpointercancel = up;
  f.onwheel = e => { if (Date.now() - (drag.w || 0) < 450) return; drag.w = Date.now(); if (e.deltaY > 0) show(at + 1); else if (at > 0) show(at - 1); };
}

/* ---------- full entry ---------- */
const wide = () => matchMedia('(min-width:720px) and (min-height:481px)').matches;
let current = null; const stack = [];
async function openEntry(w, deeper) {
  if (deeper && current && current !== w) stack.push(current); else if (!deeper) stack.length = 0;
  current = w; const d = await entry(w); if (current !== w || !d) return;
  const g = kept(w, d); let html = '', pos = null;
  for (const [i, [p, def, ex, syn]] of d.m.entries()) {
    if (p !== pos) { html += (pos ? '</ol>' : '') + `<h3>${p}</h3><ol>`; pos = p; }
    const xs = ex.length || i ? ex : g ? [g.example] : null;
    html += `<li>${esc(def)}${xs ? xs.map(x => eg(x, w)).join('') : '<div class="gap"></div>'}` +
      (syn.length ? `<div class="syn">${syn.map(s => `<button data-w="${esc(s)}">${esc(s)}</button>`).join('')}</div>` : '') + '</li>';
  }
  $('#entry').innerHTML = `<h2>${esc(w)}</h2>${d.o ? `<p class="from">from ${esc(d.o)}</p>` : ''}<div class="head"><button class="say" aria-label="Listen">${icon('sound')}</button><span>${ipa(d.p || g?.ipa)}</span>` +
    `<button class="sv" aria-label="Save"></button><button class="sh" aria-label="Share">${icon('share')}</button></div>${html}</ol>`;
  $('#entry').scrollTop = 0; entryFits();
  $('#entry .say').onclick = () => say(w);
  $('#entry .sv').onclick = () => toggleSave(w);
  $('#entry .sh').onclick = () => { const t = `${w} (${d.m[0][0]}): ${d.m[0][1]}`; window.Native ? Native.share(t) : navigator.share?.({ text: t }); };
  $('#detail').classList.add('open'); $('#scrim').classList.add('open'); paint();
  const box = $('#entry .gap');
  if (box) {
    if (navigator.onLine) box.innerHTML = shim;
    if (wide() && document.body.dataset.tab === 'random') await new Promise(r => setTimeout(r, 350));
    if (current !== w) return;
    const n = await gap(w, d);
    if (current === w) box.innerHTML = n ? eg(n.example, w) : '';
  }
}
const closeEntry = () => { $('#detail').classList.remove('open'); $('#scrim').classList.remove('open'); stack.length = 0; };
$('#entry').addEventListener('click', e => { const b = e.target.closest('[data-w]'); if (b && known.has(b.dataset.w)) { remember(b.dataset.w); openEntry(b.dataset.w, true); } });
$('#scrim').onpointerdown = e => { e.target.down = true; };
$('#scrim').onclick = e => { if (e.target.down) closeEntry(); e.target.down = false; };   // not the tap that opened it
/* Pull the sheet down from anywhere on it. While its text is scrolled, the finger scrolls; at the top, it pulls. */
(() => {
  const d = $('#detail'), text = $('#entry'), dim = $('#scrim'); let y0 = null, x0, t0, dy = 0, mode;
  d.addEventListener('touchstart', e => { if (wide() || e.touches.length > 1) return; y0 = e.touches[0].clientY; x0 = e.touches[0].clientX; t0 = e.timeStamp; dy = 0; mode = null; }, { passive: true });
  d.addEventListener('touchmove', e => {
    if (y0 === null || held) return;
    dy = e.touches[0].clientY - y0; const dx = e.touches[0].clientX - x0;
    if (!mode) { if (Math.abs(dy) < 6 && Math.abs(dx) < 6) return; mode = dy > 0 && dy > Math.abs(dx) && (text.scrollTop <= 0 || !text.contains(e.target)) ? 'pull' : 'scroll'; }
    if (mode !== 'pull') return;
    if (e.cancelable) e.preventDefault();
    d.style.transition = dim.style.transition = 'none';
    d.style.transform = `translateY(${Math.max(0, dy)}px)`; dim.style.opacity = Math.max(0, 1 - dy / d.clientHeight);
  }, { passive: false });
  const end = e => {
    if (y0 === null) return; y0 = null;
    if (mode !== 'pull') return;
    d.style.transition = d.style.transform = dim.style.transition = dim.style.opacity = '';
    if (e.type === 'touchend' && (dy > d.clientHeight * .25 || (dy > 30 && dy / (e.timeStamp - t0) > .5))) closeEntry();
  };
  d.addEventListener('touchend', end); d.addEventListener('touchcancel', end);
  $('#grip').onclick = closeEntry;
})();

/* ---------- hold any word to peek at its meaning ---------- */
let held = false;
const READ = '.card .def, .card .eg, #entry li, #entry .eg, #quiz .def, #quiz .eg';
function wordAt(x, y) {
  const r = document.caretRangeFromPoint?.(x, y), n = r?.startContainer;
  if (!n || n.nodeType !== 3) return null;
  const t = n.data, ok = c => c && /[\p{L}'’-]/u.test(c); let a = r.startOffset, b = a;
  while (ok(t[a - 1])) a--; while (ok(t[b])) b++;
  while (a < b && !/\p{L}/u.test(t[a])) a++; while (b > a && !/\p{L}/u.test(t[b - 1])) b--;
  if (a === b) return null;
  const range = document.createRange(); range.setStart(n, a); range.setEnd(n, b);
  const box = range.getBoundingClientRect();
  if (x < box.left - 14 || x > box.right + 14 || y < box.top - 14 || y > box.bottom + 14) return null;
  return { text: t.slice(a, b), range, box };
}
function meant(text) {
  const q = text.replace(/’/g, "'").toLowerCase().replace(/'s$/, ''), b = base(q);
  // "makes" -> make, but "running shoes" keeps its own entry if that is the commoner word
  const own = known.has(text) ? text : known.has(q) ? q : null;
  if (own && !(b[0] && zipf[known.get(b[0])] > zipf[known.get(own)] + 60)) return own;
  return b[0] || own || q.split('-').find(x => x.length > 2 && known.has(x)) || null;
}
const perType = d => (d.k || [0]).map(k => d.m[k]).filter((m, i, a) => a.findIndex(x => x[0] === m[0]) === i);
async function peek(hit) {
  const w = meant(hit.text), d = w && await entry(w); if (!d) return unpeek();
  const p = $('#peek'), on = () => icon(S.saved[w] ? 'mark-fill' : 'mark');
  p.innerHTML = `<div><b>${esc(w)}</b><button aria-label="Listen">${icon('sound')}</button><button aria-label="Save">${on()}</button></div>${perType(d).map(m => `<p><span class="pos">${m[0]}</span> ${esc(m[1])}</p>`).join('')}`;
  const [a, s] = p.querySelectorAll('button');
  a.onclick = e => { e.stopPropagation(); say(w); };
  s.onclick = e => { e.stopPropagation(); toggleSave(w); s.innerHTML = on(); };
  p.onclick = () => { unpeek(); if (quiz) endQuiz(); remember(w); openEntry(w, $('#detail').classList.contains('open')); };
  p.hidden = false; p.style.animation = 'none'; p.offsetWidth; p.style.animation = '';
  const h = p.offsetHeight, l = Math.min(innerWidth - p.offsetWidth - 16, Math.max(16, hit.box.left + hit.box.width / 2 - p.offsetWidth / 2));
  p.style.left = l + 'px'; p.style.top = (hit.box.top - h - 12 > 12 ? hit.box.top - h - 12 : hit.box.bottom + 12) + 'px';
}
function unpeek() { $('#peek').hidden = true; window.CSS?.highlights?.delete('held'); }
(() => {
  let timer, x, y;
  document.addEventListener('pointerdown', e => {
    held = false; clearTimeout(timer);
    if (!$('#peek').hidden && !$('#peek').contains(e.target)) { unpeek(); held = true; return; }   // this tap only closes the peek
    if (!e.isPrimary || !e.target.closest(READ)) return;
    x = e.clientX; y = e.clientY;
    timer = setTimeout(() => {
      const hit = wordAt(x, y); if (!hit) return;
      held = true; window.Native?.tick?.();
      if (window.Highlight && CSS.highlights) CSS.highlights.set('held', new Highlight(hit.range));
      peek(hit);
    }, 380);
  }, true);
  document.addEventListener('pointermove', e => { if (Math.hypot(e.clientX - x, e.clientY - y) > 9) clearTimeout(timer); }, true);
  for (const t of ['pointerup', 'pointercancel', 'scroll']) document.addEventListener(t, () => clearTimeout(timer), true);
  document.addEventListener('click', e => { if (held && !$('#peek').contains(e.target)) { e.stopPropagation(); e.preventDefault(); } held = false; }, true);
  document.addEventListener('contextmenu', e => { if (e.target.tagName !== 'INPUT') e.preventDefault(); });
})();

/* ---------- lists ---------- */
function rows(box, list, side) {
  box.innerHTML = list.map(w => `<div class="row" data-w="${esc(w)}"><span><b>${esc(w)}</b><small></small></span>${side ? `<button data-x aria-label="Remove">${icon(side)}</button>` : ''}</div>`).join('');
  const io = new IntersectionObserver(es => { for (const e of es) if (e.isIntersecting) {
    io.unobserve(e.target); entry(e.target.dataset.w).then(d => { if (d) e.target.querySelector('small').textContent = d.m[0][1]; }); } }, { root: box, rootMargin: '200px' });
  box.querySelectorAll('.row').forEach(r => io.observe(r));
}
const rowWord = e => e.target.closest('.row')?.dataset.w;

function near(a, b, max) {            // bounded edit distance, swaps count once
  if (Math.abs(a.length - b.length) > max) return 9;
  let p2, p = Array.from({ length: b.length + 1 }, (_, i) => i);
  for (let i = 1; i <= a.length; i++) {
    const c = [i]; let best = i;
    for (let j = 1; j <= b.length; j++) {
      c[j] = Math.min(p[j] + 1, c[j - 1] + 1, p[j - 1] + (a[i - 1] !== b[j - 1]));
      if (i > 1 && j > 1 && a[i - 1] === b[j - 2] && a[i - 2] === b[j - 1]) c[j] = Math.min(c[j], p2[j - 2] + 1);
      best = Math.min(best, c[j]);
    }
    if (best > max) return 9;
    p2 = p; p = c;
  }
  return p[b.length];
}
function base(q) {
  const out = []; if (forms.has(q)) out.push(forms.get(q));
  for (const [a, b] of [['ies', 'y'], ['es', ''], ['s', ''], ['ied', 'y'], ['ed', ''], ['ed', 'e'], ['ing', ''], ['ing', 'e'], ['er', ''], ['est', '']])
    if (q.endsWith(a)) { const s = q.slice(0, -a.length) + b; if (known.has(s)) out.push(s); if (/(.)\1$/.test(s) && known.has(s.slice(0, -1))) out.push(s.slice(0, -1)); }
  return out;
}
function find(q) {
  q = q.trim().toLowerCase(); if (!q) return [];
  const hits = [];
  for (let i = 0; i < words.length; i++) if (lower[i].startsWith(q)) hits.push(i);
  hits.sort((a, b) => (lower[b] === q) - (lower[a] === q) || zipf[b] - zipf[a] || words[a].length - words[b].length);
  let out = hits.slice(0, 60).map(i => words[i]);
  const b = base(q); if (b.length) out = known.has(q) ? [words[hits[0]], ...b, ...out] : [...b, ...out];
  if (hits.length < 6 && q.length > 3) {
    const max = q.length > 6 ? 2 : 1, f = [];
    for (let i = 0; i < words.length; i++) { const d = near(q, lower[i], max); if (d <= max) f.push([d * 300 - zipf[i], words[i]]); }
    out.push(...f.sort((a, b) => a[0] - b[0]).slice(0, 25).map(x => x[1]));
  }
  return [...new Set(out)];
}
$('#q').oninput = () => { $('#clear').hidden = !$('#q').value; clearTimeout(find.t); find.t = setTimeout(() => { rows($('#results'), find($('#q').value)); $('#results').scrollTop = 0; }, 90); };
$('#q').onkeydown = e => { if (e.key === 'Enter') { e.target.blur(); const w = find(e.target.value)[0]; if (w) { remember(w); openEntry(w); } } };
$('#clear').onclick = () => { $('#q').value = ''; $('#q').oninput(); $('#q').focus(); };
$('#results').onclick = e => { const w = rowWord(e); if (w) { $('#q').blur(); remember(w); openEntry(w); } };

let list = 'saved';
function mine() {
  const by = o => Object.keys(o).filter(w => known.has(w)).sort((a, b) => (o[b].t || o[b]) - (o[a].t || o[a]));
  const all = { saved: by(S.saved), history: S.history.map(h => h[0]).filter(w => known.has(w)), known: by(S.known) };
  document.querySelectorAll('.tabs button').forEach(b => { const n = all[b.dataset.list].length; b.classList.toggle('on', b.dataset.list === list); b.lastElementChild.textContent = n || ''; });
  const l = all[list].slice(0, 500);
  if (l.length) rows($('#mylist'), l, list === 'history' ? null : 'close');
  else $('#mylist').innerHTML = `<div class="empty">${icon({ saved: 'mark', history: 'history', known: 'check' }[list])}</div>`;
  const due = dueWords().length; $('#review').hidden = !due || list !== 'saved'; $('#review b').textContent = due;
}
document.querySelectorAll('.tabs button').forEach(b => b.onclick = () => { list = b.dataset.list; mine(); });
$('#mylist').onclick = e => {
  const w = rowWord(e); if (!w) return;
  if (!e.target.closest('[data-x]')) return openEntry(w);
  const old = S[list][w], k = list; delete S[k][w]; store(k); paint();
  toast(w, () => { S[k][w] = old; store(k); paint(); });
};

/* ---------- review ---------- */
let quiz = null;
function startQuiz() { quiz = { q: dueWords().slice(0, 20), n: 0 }; quiz.total = quiz.q.length; $('#quiz').hidden = false; ask(); }
function endQuiz() { quiz = null; $('#quiz').hidden = true; paint(); }
async function ask() {
  const w = quiz.q[0]; if (!w) return endQuiz();
  const d = await entry(w);
  $('#quiz').innerHTML = `<div class="top"><button aria-label="Close">${icon('close')}</button><div class="track"><i style="width:${quiz.n / quiz.total * 100}%"></i></div></div>
    <div class="face"><h1>${esc(w)}</h1><div class="hint">${icon('cards')}</div></div><div class="ans"></div>`;
  whole($('#quiz h1'));
  $('#quiz .top button').onclick = endQuiz;
  $('#quiz .face').onclick = () => {
    if ($('#quiz .def')) return say(w);
    $('#quiz .hint').outerHTML = `<div class="senses fade">${blocks(d, w, kept(w, d))}</div>`;
    $('#quiz .ans').innerHTML = `<button aria-label="Forgot">${icon('close')}</button><button aria-label="Remembered">${icon('check')}</button>`;
    const [no, yes] = $('#quiz .ans').children, s = S.saved[w];
    no.onclick = () => { s.box = 0; s.due = Date.now() + DAY; store('saved'); quiz.q.push(quiz.q.shift()); ask(); };
    yes.onclick = () => { const again = s.due > Date.now(); if (!again) { s.due = Date.now() + STEPS[Math.min(s.box, STEPS.length - 1)] * DAY; s.box++; } store('saved'); quiz.q.shift(); quiz.n++; ask(); };
  };
}
$('#review').onclick = startQuiz;

/* ---------- shell ---------- */
function paint() {
  const w = trail[at];
  if (w) { const on = !!S.saved[w]; $('#save').classList.toggle('on', on); $('#save').innerHTML = icon(on ? 'mark-fill' : 'mark'); }
  const sv = $('#entry .sv'); if (sv && current) { const on = !!S.saved[current]; sv.classList.toggle('on', on); sv.innerHTML = icon(on ? 'mark-fill' : 'mark'); }
  $('#due').hidden = !dueWords().length;
  if (document.body.dataset.tab === 'mine') mine();
}
function go(tab) {
  document.body.dataset.tab = tab; unpeek(); closeEntry();
  document.querySelectorAll('#nav button').forEach(b => b.classList.toggle('on', b.dataset.go === tab));
  if (tab === 'random') { place(); if (wide() && trail[at]) openEntry(trail[at]); }
  if (tab === 'search' && !$('#q').value) $('#q').focus();
  paint();
}
document.querySelectorAll('#nav button').forEach(b => b.onclick = () => go(b.dataset.go));
$('#next').onclick = () => show(at + 1);
$('#save').onclick = () => toggleSave(trail[at]);
$('#know').onclick = () => {
  const w = trail[at], i = at, s = S.saved[w]; S.known[w] = Date.now(); delete S.saved[w]; store('known'); store('saved'); show(at + 1);
  toast(w, () => { delete S.known[w]; if (s) S.saved[w] = s; store('known'); store('saved'); show(i); });
};
window.onBack = () => {
  if (!$('#peek').hidden) unpeek();
  else if (quiz) endQuiz(); else if (stack.length) { const w = stack.pop(); openEntry(w, true).then(() => 0); stack.pop(); }
  else if (!wide() && $('#detail').classList.contains('open')) closeEntry();
  else if (document.body.dataset.tab !== 'random') go('random'); else return false;
  return true;
};
addEventListener('resize', () => { if (at >= 0) { place(); cards.forEach(fit); } entryFits(); whole($('#quiz h1')); });
document.fonts?.ready.then(() => { cards.forEach(fit); entryFits(); });
loadIndex().then(() => { drag(); at = 0; card(0); go('random'); show(0); });
