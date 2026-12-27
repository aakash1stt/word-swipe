"""Word factory: builds dict/ from open data. No AI involved.

Usage: python pipeline/build.py <english-wordnet dir> <ipa-dict dir> [simplewiktionary.jsonl.gz] [simplewiki.xml.bz2]
"""
import bz2, collections, glob, gzip, json, os, re, sys, time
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
                senses.append([POS[pos], y['definition'][0], ex[:2], others])
            groups.append((total, senses))
        groups.sort(key=lambda g: -g[0])
        meanings = [s for _, g in groups for s in g]
        if not meanings:
            continue
        w = {'m': meanings[:14], 'c': sum(g[0] for g in groups)}
        p = clean_ipa(pron) if pron else ipa.get(lemma) or ipa.get(lemma.lower())
        if p:
            w['p'] = p
        if forms:
            w['f'] = sorted(forms)
        words[lemma] = w
    if wiki and os.path.exists(wiki):
        add_wiktionary(words, wiki, ipa)
    return words


WPOS = {'noun': 'noun', 'verb': 'verb', 'adj': 'adjective', 'adv': 'adverb', 'intj': 'exclamation',
        'prep': 'preposition', 'conj': 'conjunction', 'pron': 'pronoun', 'det': 'determiner'}

def add_wiktionary(words, path, ipa):
    """Words WordNet lacks: new ones, and small ones like 'the' and 'because'."""
    known, n = set(words), 0
    opener = gzip.open if path.endswith('.gz') else open
    with opener(path, 'rt', encoding='utf8') as f:
        for line in f:
            e = json.loads(line)
            w, pos = e.get('word', ''), WPOS.get(e.get('pos'))
            if e.get('lang_code', 'en') not in ('en', 'simple') or not pos or w in known or not re.fullmatch(r"[a-z][a-z' -]+", w):
                continue
            ms = []
            for s in e.get('senses', []):
                if s.get('form_of') or s.get('alt_of') or 'form-of' in s.get('tags', []) or not s.get('glosses'):
                    continue
                g = s['glosses'][-1].strip().rstrip('.')
                if re.match(r'(The )?(plural|past|present|third|simple past|comparative|superlative)\b', g):
                    continue
                ex = [x['text'] for x in s.get('examples', []) if x.get('text')][:2]
                ms.append([pos, g, ex, []])
            if ms:
                d = words.setdefault(w, {'m': [], 'c': 0, 'wk': 1})
                d['m'] = (d['m'] + ms)[:14]
                p = next((x['ipa'] for x in e.get('sounds', []) if x.get('ipa')), None) or ipa.get(w)
                if p and 'p' not in d:
                    d['p'] = clean_ipa(p)
                n += 1
    print('added from Wiktionary:', n)


OFFENSIVE = re.compile(r'offensive|ethnic slur|\bslur\b|derogatory|obscene|disparag|vulgar', re.I)

def is_common(w, d, words, z):
    if z < COMMON or not re.fullmatch('[a-z]{3,}', w):
        return False
    if re.search(r'fuck|shit|cunt|nigg|^cocks?$|wank|bollock|porn|gangbang|^mong$|^noone$', w):
        return False
    if any(OFFENSIVE.search(m[1]) for m in d['m'][:3]):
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


def usage_promote(words, z, dump):
    """New words are too young for the frequency list, so count in how many places they appear in this
    month's Simple English Wikipedia, and compare with words that sit right at the 'common' line."""
    path = f'{HERE}/usage.json'
    if not dump or not os.path.exists(dump):
        return json.load(open(path)) if os.path.exists(path) else {}
    edge = {w for w in words if COMMON <= z[w] < COMMON + .1 and words[w]['c'] and re.fullmatch('[a-z]{3,}', w)}
    todo = {w for w in words if z[w] == 0 and re.fullmatch('[a-z]{4,}', w)
            and (w in NEW or words[w].get('wk'))}    # older words without a score are simply rare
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
    shards, lines, pool, ex = [{} for _ in range(SHARDS)], [], 0, 0
    for w in sorted(words, key=lambda w: (w.lower(), w)):
        d = words[w]
        common = is_common(w, d, words, z[w]) or (w in promoted and not any(OFFENSIVE.search(m[1]) for m in d['m'][:3]))
        pool += common
        ex += common and bool(d['m'][0][2])
        lines.append('\t'.join([w, str(round(z[w] * 100)), '1' if common else '', ' '.join(d.get('f', []))]).rstrip('\t'))
        shards[shard(w)][w] = {k: d[k] for k in ('p', 'm') if k in d}
    for i, s in enumerate(shards):
        json.dump(s, open(f'{OUT}/{i}.json', 'w', encoding='utf8'), ensure_ascii=False, separators=(',', ':'), sort_keys=True)
    open(idx, 'w', encoding='utf8').write('\n'.join(lines) + '\n')
    json.dump({'version': int(time.strftime('%Y%m%d%H')), 'words': len(words), 'random': pool, 'new': len(NEW)},
              open(f'{OUT}/version.json', 'w'))
    print('words', len(words), 'random', pool, 'first meaning has example', ex, 'new', len(NEW))


main()
