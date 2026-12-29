"""Word factory: builds dict/ from open data. No AI involved.

Usage: python pipeline/build.py <english-wordnet dir> <ipa-dict dir> [simplewiktionary.jsonl.gz] [simplewiki.xml.bz2]
       [wikt.jsonl.gz from wikt.py] [word vectors dir]
"""
import bz2, collections, glob, gzip, json, math, os, re, sys, time
import yaml
from wordfreq import zipf_frequency

HERE = os.path.dirname(os.path.abspath(__file__))
OUT = os.path.join(HERE, '..', 'dict')
SHARDS = 256
COMMON = 2.5           # zipf score a word needs to appear in Random
Loader = getattr(yaml, 'CBaseLoader', yaml.BaseLoader)  # strings only: 'no' and 'on' are words here
POS = {'n': 'noun', 'v': 'verb', 'a': 'adjective', 's': 'adjective', 'r': 'adverb', 'e': 'name'}


def shard(word):
    h = 2166136261
    for b in word.encode():
        h = ((h ^ b) * 16777619) & 0xffffffff
    return h % SHARDS


ONSET = re.compile(r'((?:s[ptk][rɹlwj]?|[pbtdkɡgfvθðszʃʒhmnlrɹwj][rɹlwj]?|tʃ|dʒ))ˈ|((?:s[ptk][rɹlwj]?|[pbtdkɡgfvθðszʃʒhmnlrɹwj][rɹlwj]?|tʃ|dʒ))ˌ')

def clean_ipa(s):
    s = s.split(',')[0].strip().strip('/')
    s = ONSET.sub(lambda m: 'ˈ' + m[1] if m[1] else 'ˌ' + m[2], s)
    return re.sub(r'\(.*?\)|\.', '', s).replace('ɹ', 'r')


def load_ipa(root):
    out = {}
    for line in open(f'{root}/data/en_UK.txt', encoding='utf8'):
        w, _, p = line.rstrip('\n').partition('\t')
        out[w] = clean_ipa(p)
    return out


def load_counts():
    out = {}
    for line in open(f'{HERE}/sense_counts.tsv'):
        k, c = line.rstrip().split('\t')
        out[k] = int(c)
    return out


def build(wn, ipa_dir, wiki):
    counts, ipa = load_counts(), load_ipa(ipa_dir)
    syn, entries = {}, {}
    for f in glob.glob(f'{wn}/src/yaml/*.yaml'):
        name = os.path.basename(f)
        if name == 'frames.yaml':
            continue
        data = yaml.load(open(f, encoding='utf8'), Loader=Loader)
        if name.startswith('entries-'):
            for k, v in data.items():
                entries.setdefault(k, {}).update(v)
        else:
            syn.update(data)
    words = {}
    for lemma, by_pos in entries.items():
        groups, pron, forms = [], None, set()
        for pos, e in by_pos.items():
            pos = pos[0]
            for p in e.get('pronunciation', []):
                if pron is None or p.get('variety') == 'GB':
                    pron = p['value']
            forms.update(x for x in e.get('form', []) if ' ' not in x)
            total, senses = 0, []
            for s in e.get('sense', []):
                c = counts.get(s['id'], 0)
                y = syn.get(s['synset'])
                if not y:
                    continue
                total += c
                ex = []
                stem = lemma.lower()[:max(3, len(lemma) - 2)]
                for x in y.get('example', []):
                    x = x if isinstance(x, str) else x.get('text', '')
                    if stem in x.lower() and len(x.split()) > 2:
                        ex.append(x)
                others = [m for m in y.get('members', []) if m != lemma][:6]
                senses.append([POS[pos], y['definition'][0], ex[:2], others, c])
            groups.append((total, senses))
        groups.sort(key=lambda g: -g[0])
        meanings = [s for _, g in groups for s in g]
        if not meanings:
            continue
        w = {'m': meanings, 'c': sum(g[0] for g in groups)}
        p = clean_ipa(pron) if pron else ipa.get(lemma) or ipa.get(lemma.lower())
        if p:
            w['p'] = p
        if forms:
            w['f'] = sorted(forms)
        words[lemma] = w
    fixes = json.load(open(f'{HERE}/fixes.json', encoding='utf8'))   # broken WordNet lines, corrected by hand
    for d in words.values():
        for m in d['m']:
            m[1] = fixes.get(m[1], m[1])
    for w, d in words.items():
        d['m'] = [m for p in dict.fromkeys(m[0] for m in d['m']) for m in settle_ties(w, [x for x in d['m'] if x[0] == p], set())]
    if wiki and os.path.exists(wiki):
        add_wiktionary(words, wiki, ipa)
    return words


WPOS = {'noun': 'noun', 'verb': 'verb', 'adj': 'adjective', 'adv': 'adverb', 'intj': 'exclamation',
        'prep': 'preposition', 'conj': 'conjunction', 'pron': 'pronoun', 'det': 'determiner'}

def tidy(w, g):
    """'An author is the creator of a work.' -> 'the creator of a work'"""
    g = re.sub(r'\s+', ' ', g).strip(' :;.')
    g = re.sub(rf"^(?:(?:a|an|the|someone's) )?{re.escape(w)} (?:is|are|means|refers to) (?=(?:a|an|the|any|someone|something|to|very|when|not|one|things|people)\b)", '', g, flags=re.I)
    if '. ' not in g and g[:1].isupper() and (len(g.split()[0]) < 4 or g.split()[0].lower() == w
                                              or zipf_frequency(g.split()[0], 'en') > 4) and not re.match(r'[A-Z]{2}|I\b', g):
        g = g[0].lower() + g[1:]
    return g


def leads(w, g):
    """Good enough to be the first thing you read? Short, one sentence, not circular, not chatty."""
    root = w[:max(4, len(w) - 3)]
    return (12 <= len(g) <= 95 and '. ' not in g and '|' not in g and ':' not in g
            and not re.search(rf'\b{re.escape(root)}', g, re.I)
            and not re.search(r'\b(you|your|we|them|section|sb|sth|sex\w*|orgasm|x|y|2|etc)\b', g, re.I)
            and not re.match(r'(when|if|where|being|having|to have|in \w+,|something that is|used|another|short|slang|informal|more|most|describ|relat)\b', g, re.I)
            and not re.search(r'\b(needs? someone|this (page|entry|word))\b', g, re.I))


STOP = set('a an the of or and to in on for with that which who is are be by as from at it its your you if one something someone used '
           'very not being having has have can when this than into other some any'.split())

def bag(text):
    return {re.sub(r'(ing|ed|es|s|er|ly)$', '', t) for t in re.findall('[a-z]{3,}', text.lower())} - STOP


def near(a, b):
    """stairway ~ stairs ~ staircase"""
    return {x for x in a if any(x[:5] == y[:5] for y in b)}


def settle_ties(w, senses, hint):
    """WordNet has usage counts for only some words. Without them, trust the learner dictionary's first
    meaning, and push down meanings that are really short for a phrase ('escalator clause')."""
    if len(senses) < 2:
        return senses
    few = sum(m[4] for m in senses) < 8                  # a handful of counts from old books proves nothing
    def rank(m):
        level = 0 if few else -int(math.log(m[4] + 1, 3))
        return (level, any(x.startswith(w + ' ') for x in m[3]), -len(near(bag(m[1] + ' ' + ' '.join(m[3])), hint)))
    return sorted(senses, key=rank)


def card_picks(ms):
    """Which meanings to show on the card: the main one, then at most two more that are clearly
    different and really used. A new part of speech goes before a second shade of the same one."""
    total = sum(max(m[4], 0) for m in ms)
    picks, first = [0], ms[0]
    rest = list(range(1, len(ms)))
    if first[4] == -1:                                   # its WordNet twin says the same thing in other words
        twins = [i for i in rest if ms[i][0] == first[0] and ms[i][4] >= 0]
        if twins:
            twin = max(twins, key=lambda i: (len(bag(ms[i][1]) & bag(first[1])), -i))
            rest.remove(twin)
    seen_pos = {first[0]}
    def ok(i):
        m = ms[i]
        if m[4] == -1 or len(m[1]) > 110 or m[0] == 'name':
            return False
        if total >= 8 and m[4] < max(2, total * .12):
            return False
        return all(len(bag(m[1]) & bag(ms[j][1])) <= .4 * max(1, min(len(bag(m[1])), len(bag(ms[j][1])))) for j in picks)
    for want_new in (True, False):
        for i in rest:
            if len(picks) == 3:
                break
            if i not in picks and (ms[i][0] not in seen_pos) == want_new and ok(i):
                picks.append(i)
                seen_pos.add(ms[i][0])
    return [0] + sorted(picks[1:])


def add_wiktionary(words, path, ipa):
    """Simple English Wiktionary is written for learners, so its meanings go first and WordNet's follow."""
    found = collections.defaultdict(lambda: collections.defaultdict(list))
    sound = {}
    opener = gzip.open if path.endswith('.gz') else open
    with opener(path, 'rt', encoding='utf8') as f:
        for line in f:
            e = json.loads(line)
            w, pos = e.get('word', ''), WPOS.get(e.get('pos'))
            if e.get('lang_code', 'en') not in ('en', 'simple') or not pos or not re.fullmatch(r"[a-z][a-z' -]*", w):
                continue
            for s in e.get('senses', []):
                if s.get('form_of') or s.get('alt_of') or 'form-of' in s.get('tags', []) or not s.get('glosses'):
                    continue
                g = tidy(w, s['glosses'][-1])
                if len(g) < 3 or 'short section needs' in g or re.match(r'(the |an? )?(\w+ )?(\w+ )?(plural|past|present|third|participle|comparative|superlative|spelling|abbreviation|short form|form)\b.* of\b', g, re.I):
                    continue
                ex = [x['text'].strip() for x in s.get('examples', []) if x.get('text') and len(x['text']) < 160][:2]
                found[w][pos].append([pos, g, ex, [], -1])     # -1: from Wiktionary
            p = next((x['ipa'] for x in e.get('sounds', []) if x.get('ipa')), None)
            if p:
                sound.setdefault(w, p)
    new = 0
    for w, by_pos in found.items():
        d = words.setdefault(w, {'m': [], 'c': 0, 'wk': 1})
        new += 'wk' in d
        main = [m[0] for m in d['m']]                       # most used part of speech first
        order = list(dict.fromkeys([*main, *by_pos] if d['c'] >= 8 else [*by_pos, *main]))
        merged = []
        for p in order:
            old, extra = [m for m in d['m'] if m[0] == p], by_pos.get(p, [])[:5]
            hint = bag(' '.join([m[1] for m in extra[:1]] + [x for m in extra[:1] for x in m[2]]))
            old = settle_ties(w, old, hint)
            said = {m[1].lower() for m in old}
            extra = [m for m in extra if m[1].lower() not in said]
            first = [m for m in extra[:1] if leads(w, m[1])]
            if first and p == 'noun' and old and re.match(r'(to|when|things) ', first[0][1]):
                first = []
            if first and p == 'noun' and old and not first[0][1].startswith(('a ', 'an ', 'the ', 'any ', 'some')) and first[0][1].split()[0].endswith('ing'):
                first = []
            merged += first + old + [m for m in extra if m not in first]
        d['m'] = merged
        if 'p' not in d and (sound.get(w) or ipa.get(w)):
            d['p'] = clean_ipa(sound.get(w) or ipa.get(w))
    print('Wiktionary: words', len(found), 'of which new', new)


OFFENSIVE = re.compile(r'offensive|ethnic slur|\bslur\b|derogatory|obscene|disparag|vulgar', re.I)

def is_common(w, d, words, z):
    if z < COMMON or not re.fullmatch('[a-z]{3,}', w):
        return False
    if re.search(r'fuck|shit|cunt|nigg|^cocks?$|wank|bollock|porn|gangbang|^mong$|^noone$', w):
        return False
    if any(OFFENSIVE.search(m[1]) for m in d['m'][:3]):
        return False
    if re.search(r'anal sex|orgasm', d['m'][0][1]):
        return False
    if w.endswith('s') and not w.endswith('ss') and not d['c']:
        base = [w[:-1], w[:-2], w[:-3] + 'y']
        if any(b in words and zipf_frequency(b, 'en') > z - 1 for b in base):
            return False    # "clocks" is just the plural of clock
    cap = w.capitalize()
    if not d['c'] and z < 3.5 and (cap in words or w.upper() in words):
        return False        # its frequency really belongs to a name: "Bath", "PKU"
    if re.match(r'(an? |any )?(monetary unit|.{0,30}monetary unit|abbreviation|.*\bgenus\b)', d['m'][0][1]):
        return False
    return True


def letter_case(words, dump):
    """The frequency list ignores capitals, so 'ira' looks common because of people called Ira. Count how often
    each word is written small and how often as a name (capital in the middle of a sentence)."""
    path = f'{HERE}/case.tsv'
    if dump and os.path.exists(dump) and (not os.path.exists(path) or os.environ.get('GITHUB_EVENT_NAME') == 'schedule'):   # slow, so monthly only
        want = {w for w in words if re.fullmatch('[a-z]{3,}', w) and zipf_frequency(w, 'en') >= COMMON}
        small, name = collections.Counter(), collections.Counter()
        low, cap = re.compile(r'(?<![\w-])[a-z]{3,}(?![\w-])'), re.compile(r'(?<=[a-z,] )(?:[A-Z][a-z]{2,}|[A-Z]{3,})(?![\w-])')
        with bz2.open(dump, 'rt', encoding='utf8', errors='ignore') as f:
            for line in f:
                small.update(want.intersection(low.findall(line)))
                name.update(want.intersection(t.lower() for t in cap.findall(line)))
        open(path, 'w').write(''.join(f'{w}\t{small[w]}\t{name[w]}\n' for w in sorted(want)))
    if not os.path.exists(path):
        return {}
    return {w: (int(a), int(b)) for w, a, b in (l.rstrip('\n').split('\t') for l in open(path))}


def usage_promote(words, z, dump):
    """New words are too young for the frequency list, so count in how many places they appear in this
    month's Simple English Wikipedia, and compare with words that sit right at the 'common' line."""
    path = f'{HERE}/usage.json'
    if not dump or not os.path.exists(dump):
        return json.load(open(path)) if os.path.exists(path) else {}
    edge = {w for w in words if COMMON <= z[w] < COMMON + .1 and words[w]['c'] and re.fullmatch('[a-z]{3,}', w)}
    todo = {w for w in words if z[w] == 0 and re.fullmatch('[a-z]{4,}', w)
            and w in NEW}    # older words without a score are simply rare
    want, seen = edge | todo, collections.Counter()
    token = re.compile(r'(?<![\w-])[a-z]{3,}(?![\w-])')
    with bz2.open(dump, 'rt', encoding='utf8', errors='ignore') as f:
        for line in f:
            seen.update(want.intersection(token.findall(line)))
    line = max(3, sorted(seen[w] for w in edge)[len(edge) // 2])
    old = json.load(open(path)) if os.path.exists(path) else {}
    good = dict(sorted({**old, **{w: seen[w] for w in todo if seen[w] >= line}}.items()))
    json.dump(good, open(path, 'w'), indent=0)
    print('usage line', line, 'promoted', len(good), list(good)[:40])
    return good


NEW = set()
KEEP = set('frank miller turkey polish mason grand avenue bureau august griffin observatory arctic duchess premiership '
           'hulk titanic gothic ultra trek dame united honourable marshal protestant'.split())      # often names, but words worth knowing

def main():
    global NEW
    a = sys.argv[1:]
    words = build(a[0], a[1], a[2] if len(a) > 2 else None)
    idx = f'{OUT}/index.txt'
    if os.path.exists(idx):
        old = {l.split('\t')[0] for l in open(idx, encoding='utf8')}
        NEW = set(words) - old
        if len(words) < len(old) * .9:
            sys.exit(f'refusing to shrink dictionary {len(old)} -> {len(words)}')
    z = {w: zipf_frequency(w, 'en') if w.isalpha() else 0 for w in words}
    promoted = usage_promote(words, z, a[3] if len(a) > 3 else None)
    os.makedirs(OUT, exist_ok=True)
    ranker = None
    if len(a) > 5 and os.path.exists(a[4]) and os.path.isdir(a[5]):
        from senses import Ranker
        ranker = Ranker(a[4], a[5], {w for w in words if w.islower()})
    origin = {}
    if ranker:
        import origins
        origin = origins.load(a[4])
    ranked = 0
    case, dropped = letter_case(words, a[3] if len(a) > 3 else None), collections.defaultdict(list)
    shards, lines, pool, ex, many = [{} for _ in range(SHARDS)], [], 0, 0, 0
    bent = {f for w, d in words.items() for f in d.get('f', []) if f != w}      # sent, went: forms, not words to learn
    for w in sorted(words, key=lambda w: (w.lower(), w)):
        d = words[w]
        fine = is_common(w, d, words, z[w]) and not (w in bent and d['c'] < 3)
        if fine:
            taught = any(m[4] == -1 for m in d['m'])         # the learner dictionary has it as a word of its own
            why = ranker.not_a_word_to_learn(w, words, taught) if ranker else None
            small, name = case.get(w, (0, 0))
            if not why and name + small >= 5 and w not in KEEP:
                share = small / (small + name)
                # titles are capitalised too (Mighty, Velvet), so a well-translated small-letter meaning saves a word
                if share < (.035 if taught or ranker and ranker.votes(w) >= 12 else .35):
                    why = 'name'
            if why:
                dropped[why].append(w)
                fine = False
        common = fine or (w in promoted and not any(OFFENSIVE.search(m[1]) for m in d['m'][:3]))
        pool += common
        lines.append('\t'.join([w, str(round(z[w] * 100)), '1' if common else '', ' '.join(d.get('f', []))]).rstrip('\t'))
        better = ranker.merge(w, [list(m) for m in d['m']]) if ranker and w.islower() else None
        if better:
            ranked += 1
            d['m'], picks = better
            ex += common and bool(d['m'][picks[0]][2])
        if not better:
            d['m'] = [m for p in dict.fromkeys(m[0] for m in d['m']) for m in [x for x in d['m'] if x[0] == p][:8]][:24]
            picks = card_picks(d['m'])
            ex += common and bool(d['m'][0][2])
        out = {'m': [m[:4] for m in d['m']]}
        if 'p' in d:
            out['p'] = d['p']
        if w in origin:
            out['o'] = origin[w]
        if len(picks) > 1:
            out['k'] = picks
            many += common
        shards[shard(w)][w] = out
    for i, s in enumerate(shards):
        json.dump(s, open(f'{OUT}/{i}.json', 'w', encoding='utf8'), ensure_ascii=False, separators=(',', ':'), sort_keys=True)
    open(idx, 'w', encoding='utf8').write('\n'.join(lines) + '\n')
    json.dump({'version': int(time.strftime('%Y%m%d%H')), 'words': len(words), 'random': pool, 'new': len(NEW)},
              open(f'{OUT}/version.json', 'w'))
    for why, ws in dropped.items():
        print('left out of Random,', why, len(ws), ' '.join(sorted(ws, key=lambda w: -z[w])[:160]))
    print('words', len(words), 'random', pool, 'first meaning has example', ex, 'cards with 2-3 meanings', many, 'ranked by use', ranked, 'new', len(NEW))


main()
