"""Compile the reviewed glossary to runtime dictionaries; never replace user data."""
import json
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


def build():
    source = (ROOT / 'docs/refactor/glossary.md').read_text(encoding='utf-8')
    table = source.split('| Ключ |', 1)[1].split('## Правила применения', 1)[0]
    terms = {}
    for line in table.splitlines():
        if not line.startswith('|'):
            continue
        cells = [part.strip() for part in line.strip('|').split('|')]
        if len(cells) == 4 and cells[0] and cells[0][0].isalpha():
            terms[cells[0]] = dict(zip(('ru', 'en', 'me'), cells[1:]))
    if not terms or any(not value for row in terms.values() for value in row.values()):
        raise ValueError('incomplete_glossary')
    (ROOT / 'app/terms.json').write_text(json.dumps(terms, ensure_ascii=False, indent=2)+'\n', encoding='utf-8')
    config = json.loads((ROOT / 'app/site_config.json').read_text(encoding='utf-8'))
    config['auth'] = json.loads((ROOT / 'app/auth_copy.json').read_text(encoding='utf-8'))
    config['shell'] = json.loads((ROOT / 'app/shell_copy.json').read_text(encoding='utf-8'))
    (ROOT / 'app/web/redesign/assets/site-config.js').write_text(
        'window.VezdomConfig='+json.dumps({**config, 'terms':terms}, ensure_ascii=False, separators=(',', ':'))+';\n', encoding='utf-8')
    return terms


if __name__ == '__main__':
    print('Compiled glossary:', len(build()), 'terms')
