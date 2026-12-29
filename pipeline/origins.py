"""'from German' for schadenfreude, nothing for animal: only words English took as they are."""
import gzip, json, re, unicodedata

NAMES = {'la': 'Latin', 'fr': 'French', 'frm': 'French', 'it': 'Italian', 'nap': 'Italian', 'scn': 'Italian', 'vec': 'Italian', 'es': 'Spanish', 'de': 'German',
         'bar': 'German', 'gsw': 'German', 'nl': 'Dutch', 'af': 'Afrikaans', 'pt': 'Portuguese', 'grc': 'Greek', 'el': 'Greek', 'ja': 'Japanese',
         'zh': 'Chinese', 'cmn': 'Chinese', 'yue': 'Chinese', 'ko': 'Korean', 'hi': 'Hindi', 'inc-hnd': 'Hindi', 'ur': 'Urdu', 'sa': 'Sanskrit',
         'pa': 'Punjabi', 'bn': 'Bengali', 'mr': 'Marathi', 'gu': 'Gujarati', 'ta': 'Tamil', 'te': 'Telugu', 'ml': 'Malayalam', 'kn': 'Kannada',
         'fa': 'Persian', 'fa-cls': 'Persian', 'ar': 'Arabic', 'he': 'Hebrew', 'yi': 'Yiddish', 'tr': 'Turkish', 'ota': 'Turkish', 'ru': 'Russian',
         'pl': 'Polish', 'cs': 'Czech', 'hu': 'Hungarian', 'fi': 'Finnish', 'sv': 'Swedish', 'no': 'Norwegian', 'nb': 'Norwegian', 'da': 'Danish',
         'is': 'Icelandic', 'ga': 'Irish', 'gd': 'Scottish Gaelic', 'cy': 'Welsh', 'sw': 'Swahili', 'zu': 'Zulu', 'ms': 'Malay', 'id': 'Indonesian',
         'th': 'Thai', 'vi': 'Vietnamese', 'bo': 'Tibetan', 'haw': 'Hawaiian', 'mi': 'Maori', 'tl': 'Tagalog', 'uk': 'Ukrainian', 'eu': 'Basque',
         'ca': 'Catalan', 'ne': 'Nepali', 'si': 'Sinhalese', 'nah': 'Nahuatl', 'nci': 'Nahuatl', 'to': 'Tongan'}
TAKEN = {'bor', 'bor+', 'borrowed', 'ubor', 'ubor+', 'unadapted borrowing', 'lbor', 'lbor+', 'learned borrowing', 'slbor', 'obor', 'der', 'der+',
         'derived', 'uder', 'uder+'}
# written differently in Wiktionary (café, Zeitgeist), or no origin there
KNOWN = {'robot': 'Czech', 'cafe': 'French', 'fiance': 'French', 'fiancee': 'French', 'vis-a-vis': 'French', 'zeitgeist': 'German', 'safari': 'Swahili', 'resume': None,
         'cliche': 'French', 'decor': 'French', 'risque': 'French', 'touche': 'French', 'passe': 'French', 'soiree': 'French', 'protege': 'French',
         'doppelganger': 'German', 'deja vu': 'French', 'poltergeist': 'German', 'wanderlust': 'German', 'shampoo': 'Hindi', 'bungalow': 'Hindi',
         'chutney': 'Hindi', 'pajamas': 'Hindi', 'thug': 'Hindi', 'loot': 'Hindi', 'naive': 'French'}

# feel fully English today, whatever their history: rejection, surface, operator
PLAIN = re.compile(r'(tion|sion|ble|ment|ent|ant|al|ate|ite|ine|ude|ure|ose|ase|ide|ence|ance|ism|ist|type|cule|logue|ium|tor|ct|ic|ive|ify|ous|eous|face|ene|ane|gen|ode|phone|graphe?|meter|metre|ate|ize|ise|ation|ility|ity|lyse|sis)$')
KEPT = set('restaurant croissant savant denouement debutant confidant gourmet boutique antique critique technique unique mystique '
           'concierge courant fiance cuisine limousine valise reprise machine routine moderne entente detente couture haute'.split())


def flat(s):
    s = unicodedata.normalize('NFD', s.lower())
    return re.sub(r'[^a-z ]', '', re.sub(r"[-'’]", ' ', ''.join(c for c in s if not unicodedata.combining(c)))).split()


def load(path):
    out = {}
    for line in gzip.open(path, 'rt', encoding='utf8'):
        e = json.loads(line)
        w, et = e['w'], e.get('et')
        if w in out:
            continue                                    # the first entry is the main word
        out[w] = None
        if not et or et[0] not in TAKEN:
            continue
        lang = NAMES.get(et[1]) or ('Latin' if et[1].startswith('la-') or et[1] in ('ML.', 'NL.', 'LL.') else None)
        if not lang:
            continue
        mine, theirs = flat(w), flat(re.sub(r'“[^”]*”', '', et[2]))
        same = any(theirs[i:i + len(mine)] == mine for i in range(len(theirs)))
        part = len(mine) > 1 and et[0] not in ('der', 'uder') and mine[0] in theirs      # status quo: only 'status' is linked
        if lang in ('French', 'Latin') and len(mine) == 1 and not et[0].startswith(('ubor', 'unadapted')) and w not in KEPT \
                and PLAIN.search(w) and not (lang == 'Latin' and w.endswith('sis')):
            continue
        if same or part or et[1] == 'inc-hnd' and et[0].startswith('bor'):
            out[w] = lang
    out.update(KNOWN)
    return {w: l for w, l in out.items() if l}
