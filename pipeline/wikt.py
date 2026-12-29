"""Reads the full English Wiktionary (JSON lines on stdin) and keeps only what ranking needs, for our own words."""
import collections, gzip, json, sys

ROOTS = {'bor', 'bor+', 'borrowed', 'ubor', 'ubor+', 'unadapted borrowing', 'lbor', 'lbor+', 'learned borrowing', 'slbor', 'obor',
         'der', 'der+', 'derived', 'uder', 'uder+', 'inh', 'inh+', 'inherited', 'cal', 'calque', 'clq', 'af', 'affix', 'suffix', 'prefix', 'compound', 'com',
         'blend', 'clipping', 'back-formation', 'bf', 'named-after', 'onomatopoeic', 'onom'}

want = {l.split('\t')[0] for l in open(sys.argv[1], encoding='utf8')}
n = 0
with gzip.open(sys.argv[2], 'wt', encoding='utf8') as out:
    for line in sys.stdin:
        if '"lang_code": "en"' not in line and '"lang_code":"en"' not in line:
            continue
        try:
            e = json.loads(line)
        except ValueError:
            continue
        w = e.get('word')
        if w not in want or not w.islower():
            continue
        votes = collections.Counter(t.get('sense', '') for x in [e, *e.get('senses', [])] for t in x.get('translations', []))
        senses = [{'g': s.get('glosses', []), 't': s.get('tags', []), 'o': bool(s.get('topics')),
                   'a': [x.get('word') for x in s.get('alt_of', []) + s.get('form_of', [])],
                   'y': [x.get('word') for x in s.get('synonyms', [])][:8],
                   'x': [(x.get('text') or '')[:200] for x in s.get('examples', []) if x.get('type') not in ('quotation', 'quote')][:3]}
                  for s in e.get('senses', [])]
        root = next((t for t in e.get('etymology_templates', []) if t.get('name') in ROOTS), None)      # where it came from, nearest step first
        et = [root['name'], (root.get('args') or {}).get('2', ''), (root.get('expansion') or '')[:140]] if root else None
        out.write(json.dumps({'w': w, 'et': et, 'p': e.get('pos'), 's': senses, 'tr': votes}, ensure_ascii=False) + '\n')
        n += 1
print('Wiktionary entries', n)
if n < 40000:
    sys.exit('too few entries')
