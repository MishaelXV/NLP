"""Extract references to legal provisions using the supplied law dictionary."""
import itertools
import json
import re
from pathlib import Path

TOKEN = re.compile(r'[а-яёa-z0-9]+', re.I)
# Normalize common inflections only in grammatical words preceding a law title.
FORMS = {
    'кодекса': 'кодекс', 'кодексу': 'кодекс', 'кодексом': 'кодекс', 'кодексе': 'кодекс',
    'закона': 'закон', 'закону': 'закон', 'законом': 'закон', 'законе': 'закон',
    'федерального': 'федеральный', 'федеральному': 'федеральный', 'федеральным': 'федеральный', 'федеральном': 'федеральный',
    'российской': 'российская', 'российскую': 'российская', 'российским': 'российская',
    'федерации': 'федерация', 'конституции': 'конституция', 'конституцию': 'конституция',
}
ADJECTIVE_END = re.compile(r'(ого|его|ому|ему|ым|им|ом|ем|ой|ая|ое|ые|ых|ий|ый)$')
def normalize(word):
    word = word.lower().replace('ё', 'е')
    word = word.replace('c', 'с') if word in ('cк', 'CК') else word
    word = FORMS.get(word, word)
    if len(word) > 7:
        word = ADJECTIVE_END.sub('', word)
    return word

class LawIndex:
    def __init__(self, path):
        data = json.loads(Path(path).read_text(encoding='utf-8'))
        self.trie = {}
        numbers = {}
        for key, aliases in data.items():
            for alias in aliases:
                match = re.match(r'(?:Федеральный закон|ФЗ)\s*№\s*(\d+)\s*[-–—]\s*ФЗ(?:\s|$)', alias, re.I)
                if match:
                    numbers.setdefault(match.group(1), set()).add(int(key))
        for number, ids in numbers.items():
            if len(ids) == 1:
                self._add(f'закон № {number}-ФЗ', next(iter(ids)))
        for law_id, aliases in data.items():
            for alias in aliases:
                # Statutes are commonly cited with the date before the number.
                match = re.search(r'(№\s*\d+\s*[-–—]\s*ФЗ)\s+(от\s+\d{1,2}\.\d{1,2}\.\d{4})', alias, re.I)
                variants = [alias]
                if match:
                    variants.append(alias[:match.start()] + match.group(2) + ' ' + match.group(1) + alias[match.end():])
                    variants.append(alias[:match.start()] + match.group(2) + ' ' + match.group(1))
                for variant in variants:
                    self._add(variant, int(law_id))

    def _add(self, alias, law_id):
                words = [normalize(m.group()) for m in TOKEN.finditer(alias)]
                if not words or len(words) > 35:
                    return
                node = self.trie
                for word in words:
                    node = node.setdefault(word, {})
                node.setdefault(None, law_id)

    def find(self, text):
        tokens = list(TOKEN.finditer(text))
        words = [normalize(t.group()) for t in tokens]
        results = []
        i = 0
        while i < len(tokens):
            node = self.trie
            best = None
            j = i
            while j < len(tokens) and words[j] in node:
                if j > i and (len(text[tokens[j-1].end():tokens[j].start()]) > 12 or '\n' in text[tokens[j-1].end():tokens[j].start()]):
                    break
                node = node[words[j]]
                if None in node:
                    best = (tokens[i].start(), tokens[j].end(), node[None])
                j += 1
            if best:
                results.append(best)
                while i < len(tokens) and tokens[i].start() < best[1]: i += 1
            else:
                i += 1
        return results

# A component value may be numeric, decimal, hyphenated or a single letter.
VALUE = r'(?:\d+(?:[.\-–—]\d+)*(?:[а-яa-z])?|[а-яa-z](?![а-яa-z.]))'
VALUES = rf'(?:[«"„\'‘(]?\s*{VALUE}\s*[»"\'’)]?)(?:\s*(?:,|;|\bи\b|\bили\b)\s*[«"„\'‘(]?\s*{VALUE}\s*[»"\'’)]?)*'
MARK = r'(?P<kind>подпункт(?:а|у|е|ом|ы|ов|ах)?|подп\.(?=\s|\d)|пп?\.(?=\s|\d)|пп(?=\s)|пункт(?:а|у|е|ом|ы|ов|ах)?|пунта|п\.(?=\s|\d)|част(?:ь|и|ью|ях|ей)|ч\.(?=\s|\d)|стат(?:ья|ьи|ье|ью|ьей|ей|ях|ьям|ьями)|ст\.(?=\s|\d)|ст(?=\s))'
COMPONENT = re.compile(rf'(?<![а-яa-z]){MARK}(?![а-яa-z])\s*(?:№\s*)?({VALUES})(?![а-яa-z0-9])', re.I)
ITEM = re.compile(VALUE, re.I)
SEPARATOR = re.compile(r'^\s*(?:(?:,|;|[«"„]|\bи\b|\bили\b|\bв\b|\bнастоящ(?:ей|его)\b|\b(?:федерального\s+)?закона\b)\s*)*$', re.I)

def kind_name(word):
    word = word.lower()
    if word.startswith(('подпункт', 'подп.', 'пп')): return 'subpoint_article'
    if word.startswith('ст'): return 'article'
    if word.startswith(('част', 'ч.')): return 'part'
    return 'point_article'

def detect(text, index):
    output = []
    previous_end = 0
    for start, end, law_id in index.find(text):
        # Only attach a consecutive sequence of provision markers immediately before the law.
        region_start = max(previous_end, start - 500)
        region = text[region_start:start]
        components = list(COMPONENT.finditer(region))
        chosen = []
        cursor = len(region)
        for m in reversed(components):
            if not SEPARATOR.fullmatch(region[m.end():cursor]): break
            field = kind_name(m.group('kind'))
            values = [v for v in ITEM.findall(m.group(2)) if v.lower() not in ('и', 'или')]
            chosen.append((field, values))
            cursor = m.start()
        if chosen:
            ordered = list(reversed(chosen))
            # Keep separately written point/article pairs together.
            if sum(f == 'article' for f, _ in ordered) > 1 and sum(f in ('point_article', 'part') for f, _ in ordered) > 1:
                groups, pending = [], []
                for item in ordered:
                    pending.append(item)
                    if item[0] == 'article':
                        groups.append(pending)
                        pending = []
                if pending:
                    groups[-1].extend(pending)
            else:
                groups = [ordered]
            for group in groups:
                fields = {}
                for field, values in group:
                    fields.setdefault(field, []).extend(values)
                if 'part' in fields:
                    # A point inside a part occupies the lowest available level.
                    if 'point_article' in fields and 'subpoint_article' not in fields:
                        fields['subpoint_article'] = fields.pop('point_article')
                    fields['point_article'] = fields.pop('part')
                for article, point, subpoint in itertools.product(fields.get('article', [None]), fields.get('point_article', [None]), fields.get('subpoint_article', [None])):
                    output.append({'law_id': law_id, 'article': article, 'point_article': point, 'subpoint_article': subpoint})
        previous_end = end
    return output
