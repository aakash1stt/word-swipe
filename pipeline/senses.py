"""Which meaning do people really use? No AI chat model, just evidence from four places:
  1. Wiktionary's labels: obsolete, archaic, dated, rare... meanings go last.
  2. Votes: how many languages bothered to translate each meaning (escalator: moving stairs 111, contract clause 0).
  3. Company: how close a meaning is to the words this word is normally used with (word vectors).
  4. Agreement: whether WordNet and Simple English Wiktionary also put that meaning near the top.
"""
import collections, functools, gzip, json, os, re
import numpy as np
from spacy.strings import StringStore
from spacy.vectors import Vectors
from wordfreq import word_frequency, zipf_frequency

DEAD = {'obsolete', 'archaic', 'dated', 'rare', 'misspelling', 'nonstandard', 'dialectal', 'regional', 'uncommon',
        'proscribed', 'Scotland', 'Northern-England', 'Early-Modern', 'poetic', 'ellipsis', 'abbreviation', 'initialism', 'acronym', 'clipping',
        'South-Africa', 'Philippines', 'Ireland', 'Australia', 'New-Zealand', 'Nigeria', 'Singapore', 'Jamaica', 'Wales', 'Hong-Kong', 'Malaysia'}
RUDE = {'vulgar', 'offensive', 'derogatory', 'slur', 'ethnic'}
ALT = {'alt-of', 'form-of', 'alternative', 'misspelling'}
POINTER = re.compile(r"(alternative|obsolete|archaic|misspelling|plural|synonym of|present participle|simple past|past participle|"
                     r"for quotations|often followed|used to form|see |chiefly with|inflection|comparative|superlative|gerund|initialism|abbreviation|short for)\b|.*\b(spelling|form) of \S+$", re.I)
LEANS = re.compile(r"\b(this|these|such an?|such) (\w+ )?(plant|tree|fish|animal|bird|rodent|institution|fruit|flower|creature|substance|"
                   r"material|sense|process|kind|act|action|game|instrument|device|structure|metal|insect|disease|style|dish|person|place|thing|"
                   r"organ|language|species|genus|colou?r|drink|quality|condition|activity|event)s?\b|^(such|the same|as above|one of these|the above)\b", re.I)
WPOS = {'noun': 'noun', 'verb': 'verb', 'adj': 'adjective', 'adv': 'adverb', 'intj': 'exclamation', 'prep': 'preposition',
        'conj': 'conjunction', 'pron': 'pronoun', 'det': 'determiner', 'num': 'number'}
STOP = set('a an the of or and to in on for with that which who is are be by as from at it its your you if one something someone used very '
           'not being having has have can when this than into other some any especially usually etc make made'.split())


class Ranker:
    def __init__(self, wikt, vectors, known):
        self.known = known
        self.leads = json.load(open(os.path.join(os.path.dirname(os.path.abspath(__file__)), 'leads.json')))
        self.weights = json.load(open(os.path.join(os.path.dirname(os.path.abspath(__file__)), 'weights.json')))
        self.W = collections.defaultdict(list)
        for line in gzip.open(wikt, 'rt', encoding='utf8'):
            e = json.loads(line)
            self.W[e['w']].append(e)
        self.ss = StringStore().from_disk(vectors + '/strings.json')
        self.V = Vectors(strings=self.ss).from_disk(vectors)

    @functools.lru_cache(200000)
    def vec(self, w):
        r = self.V.key2row.get(self.ss.add(w))
        if r is None:
            return None
        x = self.V.data[r]
        n = np.linalg.norm(x)
        return x / n if n else None

    @functools.lru_cache(200000)
    def weight(self, w):
        return 1e-3 / (1e-3 + word_frequency(w, 'en'))

    @staticmethod
    def bow(text, w):
        k = max(4, len(w) - 2)
        return [t for t in re.findall('[a-z]{2,}', text.lower()) if t not in STOP and t[:k] != w[:k]]

    @staticmethod
    def roots(text):
        return {t[:5] for t in re.findall('[a-z]{3,}', text.lower()) if t not in STOP}

    def emb(self, text, w, extra=()):
        a = np.zeros(300)
        for t, k in [(text, 1.), *((x, 1.5) for x in extra if x)]:
            for u in self.bow(t, w):
                q = self.vec(u)
                if q is not None:
                    a += k * self.weight(u) * q
        n = np.linalg.norm(a)
        return a / n if n else a

    def senses(self, w, deep=False):
        out, votes, groups, alts = [], [], [], collections.Counter()
        for ei, e in enumerate(self.W.get(w, [])):
            pos, ss = WPOS.get(e['p']), []
            if not pos:
                continue
            for i, s in enumerate(e['s']):
                if not s['g']:
                    continue
                g, t = s['g'][-1].strip(), set(s['t'])
                if t & ALT or POINTER.match(g):
                    if s['a'] and s['a'][0] and s['a'][0] != w and t & {'alternative', 'alt-of'} and not t & DEAD and 'spelling' in g.lower():
                        alts[s['a'][0]] += 1
                    continue
                full = ' '.join(s['g'])
                ss.append(dict(pos=pos, g=g, t=t, o=s['o'], x=s['x'], y=s['y'], i=i, ei=ei, tr=0, lean=bool(LEANS.search(g) or pos == 'noun' and re.search(r'\b(this|these) (?!world|time|moment|day|way)\w', g)), e=self.emb(full, ''), b=self.roots(full)))
            votes += [(pos, ss, hi, head, n) for hi, (head, n) in enumerate(e['tr'].items()) if head]
            groups.append(ss)
        nouns = [s for ss in groups for s in ss if s['pos'] == 'noun']
        for pos, ss, hi, head, n in votes:
            if pos == 'verb' and nouns and not head.lower().startswith('to '):      # filed under the wrong word type
                ss = nouns
            if not ss:
                continue
            h, hb = self.emb(head, ''), self.roots(head)
            def fit(j):
                both = len(hb & ss[j]['b'])
                return (float(ss[j]['e'] @ h) + .3 * both / max(1, len(hb)) + .5 * both / max(1, len(hb | ss[j]['b']))
                        - .05 * abs(j - hi) - .4 * bool(ss[j]['t'] & DEAD))
            j = max(range(len(ss)), key=fit)
            ss[j]['tr'] = max(ss[j]['tr'], n)
        for ss in groups:
            for j, s in enumerate(ss):          # "the flower of this plant" makes no sense alone: its votes go to the plant
                if s['lean']:
                    owner = next((x for x in reversed(ss[:j]) if not x['lean']), None)
                    if owner:
                        owner['tr'] = max(owner['tr'], s['tr'])
            out += [s for s in ss if not s['lean']]
        if alts and not deep and all(not s['tr'] for s in out):      # cypher -> cipher
            out = self.senses(alts.most_common(1)[0][0], True) + out
        return out

    def votes(self, w):
        return max([s['tr'] for s in self.senses(w) if not s['t'] & DEAD] or [0])

    def not_a_word_to_learn(self, w, words, taught):
        """'placed' and 'lowest' are only forms of place and low; 'ira' is not an English word at all."""
        if taught:
            return None
        entries = self.W.get(w, [])
        if not entries:
            return 'not in Wiktionary' if not words[w]['c'] else None
        base = next((x for e in entries for s in e['s'] if 'form-of' in s['t'] for x in s['a'] if x and x != w and x in words), None)
        if base and self.votes(w) < 10:
            return 'form'
        return None

    def ranked(self, w, old):
        ss = self.senses(w)
        v = self.vec(w)
        for m in old:
            if len(m) < 6:
                m.append(self.emb(m[1], w, m[3]))
        voted = {s['ei'] for s in ss if s['tr']}         # big words keep some translations on a page we do not have
        best = max([s['tr'] for s in ss] or [0])
        learner, wordnet = [m for m in old if m[4] == -1], [m for m in old if m[4] != -1]
        for s in ss:
            x, t = self.emb(s['g'], w, s['y']), s['t']
            near = lambda ms: max([float(x @ m[5]) for m in ms] or [0])
            f = {'share': s['tr'] / best if best else 0, 'logtr': np.log2(1 + s['tr']) / 7, 'company': float(x @ v) if v is not None else 0,
                 'agree': near(wordnet), 'learner1': near(learner[:1]), 'learner': near(learner),
                 'pos_in_entry': min(s['i'], 8) / 8, 'entry': min(s['ei'], 4) / 4, 'dead': bool(t & DEAD), 'topic': bool(s['o']),
                 'circular': bool(re.search(r'\b' + re.escape(w[:max(4, len(w) - 3)]), s['g'], re.I)), 'slang': 'slang' in t or 'informal' in t,
                 'rude': bool(t & RUDE), 'oneword': len(s['g'].split()) < 3, 'hist': 'historical' in t,
                 'imputed': s['ei'] not in voted and bool(voted), 'fewx': not s['x'], 'fig': bool(t & {'figuratively', 'broadly'})}
            s['sc'] = sum(k * f[n] for n, k in self.weights['inside'].items())
            hint = self.leads.get(f"{w}|{s['pos']}")
            if hint and re.search(r'\b' + hint, s['g'], re.I):
                s['sc'] += 20
            s['across'] = sum(k * f[n] for n, k in self.weights['across'].items())
        return sorted(ss, key=lambda s: -s['sc'])

    def trim(self, g):
        """Long scholarly lines, cut at a natural stop."""
        g = re.sub(r'\s+', ' ', g).strip(' .:;')
        g = re.sub(r'^\([^)]*\)\s*', '', g)
        if '. ' in g and len(g.split('. ')[0].split()) >= 4:
            g = g.split('. ')[0]
        if len(g) > 90:
            g = re.sub(r'\s*\((?:see|note|compare|e\.g|i\.e|also|especially|usually|as |such)[^)]*\)', '', g, flags=re.I)
        for sep in ('; ', ': ', '. ', ', especially ', ', typically ', ', usually ', ', such as ', ', including ', ' ('):
            if len(g) > 90 and sep in g and len(g.split(sep)[0].split()) >= 4:
                g = g.split(sep)[0]
        if len(g) > 110:
            cuts = [m.start() for m in re.finditer(r", | which | so that | in order to | to | when | for | with ", g) if 45 <= m.start() <= 110]
            g = g[:cuts[-1]] if cuts else g
        g = g.strip(' ,;:')
        g = re.sub(r'\s+(or|and|but|which|that|to|of|a|an|the|with|for|in)$', '', g).strip(' ,;:')
        g = re.sub(r'\s*\((verb |noun )?etymology[^)]*\)', '', g, flags=re.I)
        first = re.match(r"[A-Za-z]*", g)[0]
        if first != 'I' and (first[1:].islower() or len(first) == 1) and (first.lower() in self.known or zipf_frequency(first.lower(), 'en') > 4):
            g = g[:1].lower() + g[1:]
        if re.match(r'to \w', g):
            g = g[3:]
        return g

    def plain(self, g):
        zs = [min(6, zipf_frequency(t, 'en')) for t in self.bow(g, '')] or [0]
        return sum(zs) / len(zs) + .35 * min(zs) - .012 * max(0, len(g) - 45) - .4 * ('(' in g) - .3 * (';' in g)

    def merge(self, w, old):
        """New meaning list and which of them go on the card."""
        ss = [s for s in self.ranked(w, old)]
        live = [s for s in ss if not s['t'] & DEAD]
        if not live:
            return None
        used, new = set(), []
        per, few = collections.Counter(), []
        for s in live:                                  # a fair share for every word type
            per[s['pos']] += 1
            if per[s['pos']] <= 7:
                few.append(s)
        for s in few:
            text = self.trim(s['g'])
            if len(text) < 3:
                continue
            x = self.emb(s['g'], w, s['y'])
            twin = max((i for i in range(len(old)) if i not in used and old[i][0] == s['pos']), key=lambda i: float(x @ old[i][5]), default=None)
            sim = float(x @ old[twin][5]) if twin is not None else 0
            if twin is not None:                        # the two lines must be each other's best match
                rival = max(float(self.emb(r['g'], w, r['y']) @ old[twin][5]) for r in ss if r['pos'] == s['pos'])
                if rival > sim + .02:
                    twin, sim = None, 0
            shared = len(set(self.bow(text, w)) & set(self.bow(old[twin][1], w))) if twin is not None else 0
            ex, syn = [t for t in (re.split(r'\s{3,}|\n', t.strip())[0] for t in s['x'] if not re.search(r'quotations using this|Citations:', t)) if 12 < len(t) < 140 and '\n' not in t][:2], [y for y in s['y'] if y and ' ' not in y][:6]
            if twin is not None and (sim > .8 or sim > .62 and shared):
                used.add(twin)
                o = old[twin]
                heavy = max([m[4] for m in old if m[0] == s['pos']] or [0])
                if 8 < len(o[1]) < 130 and 'used of' not in o[1] and not LEANS.search(o[1]) and (heavy < 5 or o[4] == -1 or o[4] >= .3 * heavy) and self.plain(o[1]) > self.plain(text) + .15 and not re.search(r'\b(you|sb|sth)\b|' + re.escape(w[:max(4, len(w) - 3)]), o[1], re.I):
                    text = o[1]                       # same meaning, simpler words
                ex, syn = ex or o[2], list(dict.fromkeys(o[3] + syn))[:6]
            new.append(dict(m=[s['pos'], text, ex, syn], e=x, tr=s['tr'], sc=s['sc'], across=s['across'], rude=bool(s['t'] & RUDE), o=s['o']))
        if not new:
            return None
        # One block per word type that is really in use: noun, verb... each led by its own main meaning.
        lead = {}
        for n in new:
            lead.setdefault(n['m'][0], n)
        votes = max(n['tr'] for n in new)
        counted = collections.Counter()
        for m in old:
            counted[m[0]] += max(m[4], 0)
        total, taught = sum(counted.values()), {m[0] for m in old if m[4] == -1}
        def in_use(p):
            if total >= 8 and counted[p] >= .1 * total or p in taught:
                return True
            return lead[p]['tr'] >= max(5, votes * (.4 if taught or total >= 8 else .2))
        types = sorted(lead, key=lambda p: -lead[p]['across'] - (.8 * counted[p] / total if total >= 8 else 0) - .4 * (p in taught))
        types = [types[0]] + [p for p in types[1:] if in_use(p) and not lead[p]['rude'] and len(lead[p]['m'][1]) <= 170][:2]
        picks = [lead[p] for p in types]
        best = picks[0]
        for n in new:                                   # room left: a clearly different second or third meaning
            if len(picks) == 3:
                break
            if any(n is p for p in picks) or n['m'][0] not in types or n['rude'] or len(n['m'][1]) > 110:
                continue
            if n['tr'] < max(5, .15 * best['tr']) or n['sc'] < lead[n['m'][0]]['sc'] - 2.2:
                continue
            if any(float(n['e'] @ p['e']) > .8 and len(self.roots(n['m'][1]) & self.roots(p['m'][1])) > 1 for p in picks):
                continue
            picks.append(n)
        picks.sort(key=lambda n: types.index(n['m'][0]))
        rest = [m[:4] for i, m in enumerate(old) if i not in used and not any(float(m[5] @ n['e']) > .72 for n in new)]
        body = [n['m'] for n in picks + [n for n in new if not any(n is p for p in picks)]] + rest
        said = set()                                    # show a synonym once, not under every meaning
        for m in body:
            m[3] = [y for y in m[3] if not (y in said or said.add(y))]
        order = list(dict.fromkeys(m[0] for m in body))
        final = [m for p in order for m in [x for x in body if x[0] == p][:8]][:28]
        chosen = [i for i, m in enumerate(final) if any(m is p['m'] for p in picks)]
        return final, chosen
